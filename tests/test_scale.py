import asyncio
import importlib
import json
import shutil
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from cashlane.devices import SimBaggingScale, SimCardTerminal, SimCashAcceptor, SimDispenser
from cashlane.i18n import fr, fr_staff, has_french
from cashlane.lane import Lane, LaneError

CATALOG = Path(__file__).resolve().parent.parent / "data" / "catalog.json"
MILK = "2000000000015"  # 1030 g, €1.19
BAGUETTE = "B01"        # 250 g, €1.10


def run(coro):
    return asyncio.run(coro)


def make_lane(tmp_path, extra_catalog=None):
    items = json.loads(CATALOG.read_text(encoding="utf-8"))
    if extra_catalog:
        items.extend(extra_catalog)
    (tmp_path / "catalog.json").write_text(json.dumps(items), encoding="utf-8")
    scale = SimBaggingScale()
    lane = Lane(
        tmp_path,
        SimCashAcceptor(speed=0),
        SimDispenser(speed=0),
        SimCardTerminal(speed=0),
        scale=scale,
    )
    return lane, scale


def server_app(tmp_path, monkeypatch, simulator="on"):
    shutil.copy(CATALOG, tmp_path / "catalog.json")
    monkeypatch.setenv("CASHLANE_DATA", str(tmp_path))
    monkeypatch.setenv("CASHLANE_DEVICES", "simulated")
    monkeypatch.setenv("CASHLANE_STAFF_PIN", "135790")
    monkeypatch.setenv("CASHLANE_SIMULATOR", simulator)
    monkeypatch.setenv("CASHLANE_SCALE", "on")
    sys.modules.pop("cashlane.server", None)
    return importlib.import_module("cashlane.server")


def test_scan_locks_payment_until_bagged_within_tolerance(tmp_path):
    async def go():
        lane, scale = make_lane(tmp_path)
        await lane.scan(MILK)  # 1030 g -> 5% tolerance = 52 g
        st = lane.scale_status()
        assert st["status"] == "missing" and st["locked"] is True

        with pytest.raises(LaneError, match="bagging area"):
            await lane.pay_cash()
        with pytest.raises(LaneError, match="bagging area"):
            await lane.pay_card()

        # Within 5% tolerance (1030 - 40 = 990 g)
        await scale.set_weight(990)
        st = lane.scale_status()
        assert st["status"] == "ok" and st["locked"] is False

        await lane.pay_card()
        assert lane.session.state == "done"

    run(go())


def test_unexpected_item_locks_alerts_and_clears_when_removed(tmp_path):
    async def go():
        lane, scale = make_lane(tmp_path)
        await lane.scan(BAGUETTE)  # 250 g
        await scale.set_weight(250)
        assert lane.scale_status()["status"] == "ok"

        await scale.add_weight(300)  # +300 g unscanned item
        st = lane.scale_status()
        assert st["status"] == "unexpected" and st["locked"] is True
        assert lane.message and "Unexpected item" in lane.message["text"]
        assert any(a["kind"] == "scale" for a in lane.snapshot()["alerts"])

        with pytest.raises(LaneError, match="Unexpected item"):
            await lane.pay_card()

        await scale.add_weight(-300)
        assert lane.scale_status()["status"] == "ok"
        assert lane.message is None
        assert not any(a["kind"] == "scale" for a in lane.snapshot()["alerts"])

    run(go())


def test_digital_and_zero_weight_items_bypass_scale(tmp_path):
    async def go():
        lane, scale = make_lane(
            tmp_path,
            extra_catalog=[
                {"barcode": "9990001", "name": "Gift voucher digital", "name_fr": "Carte cadeau numérique", "price": 500, "weight_g": 0, "skip_scale": True},
            ],
        )
        await lane.scan("9990001")
        st = lane.scale_status()
        assert st["expected_g"] == 0 and st["status"] == "ok" and not st["locked"]
        await lane.pay_card()
        assert lane.session.state == "done"

    run(go())


def test_own_bag_tare_rules(tmp_path):
    async def go():
        lane, scale = make_lane(tmp_path)

        # Cannot tare empty scale
        with pytest.raises(LaneError, match="Place your own bag"):
            await lane.use_own_bag()

        # Too heavy (> 500 g)
        await scale.set_weight(650)
        with pytest.raises(LaneError, match="too heavy"):
            await lane.use_own_bag()

        # Valid 150 g bag before scanning
        await scale.set_weight(150)
        await lane.use_own_bag()
        assert scale.tare_grams == 150
        assert scale.grams == 0
        assert lane.scale_status()["status"] == "ok"

        # Scan baguette (250 g), place on bag (raw = 400 g, net = 250 g)
        await lane.scan(BAGUETTE)
        assert lane.scale_status()["status"] == "missing"
        await scale.set_weight(400)
        assert lane.scale_status()["status"] == "ok"

        # Cannot tare own bag after items are scanned
        with pytest.raises(LaneError, match="before scanning"):
            await lane.use_own_bag()

    run(go())


def test_staff_override_unlocks_current_mismatch_and_logs_to_audit(tmp_path):
    async def go():
        lane, scale = make_lane(tmp_path)
        await lane.scan(BAGUETTE)  # 250 g
        await scale.set_weight(400)  # 150 g heavier (e.g. packaging variation)
        assert lane.scale_status()["status"] == "unexpected"

        await lane.approve_scale_weight()
        st = lane.scale_status()
        assert st["status"] == "ok" and st["overrides"] == 1

        # Subsequent unscanned item still triggers mismatch
        await scale.add_weight(200)
        assert lane.scale_status()["status"] == "unexpected"
        await scale.add_weight(-200)
        assert lane.scale_status()["status"] == "ok"

        await lane.pay_card()
        assert lane.session.state == "done"
        tx = json.loads((tmp_path / "transactions.jsonl").read_text(encoding="utf-8").splitlines()[-1])
        assert tx["bagging_weight_g"] == 400
        assert tx["scale_overrides"] == 1

        # New session resets simulated scale
        await lane.new_session()
        assert scale.raw_grams == 0 and scale.tare_grams == 0

    run(go())


def test_scale_overload_and_fault_clear(tmp_path):
    async def go():
        lane, scale = make_lane(tmp_path)
        await lane.scan(BAGUETTE)
        await scale.set_weight(35000)  # > 30000 g max
        st = lane.scale_status()
        assert st["status"] == "fault" and st["locked"] is True
        assert any("Bagging scale:" in a.get("text", "") for a in lane.snapshot()["alerts"])

        with pytest.raises(LaneError, match="scale fault"):
            await lane.pay_cash()

        await lane.clear_fault()
        assert scale.fault is None
        assert scale.raw_grams == 0

    run(go())


def test_scale_server_endpoints_and_auth(tmp_path, monkeypatch):
    s = server_app(tmp_path, monkeypatch, simulator="on")
    with TestClient(s.app) as c:
        # Own bag flow via HTTP
        c.post("/api/sim/scale/delta", json={"grams": 150})
        r = c.post("/api/scale/own-bag")
        assert r.status_code == 200
        assert r.json()["session"]["scale"]["tare_g"] == 150

        # Scan blocks card payment until bagged
        c.post("/api/scan", json={"code": BAGUETTE})
        r = c.post("/api/pay/card")
        assert r.status_code == 409
        assert "fr" in r.json()["detail"]

        # Staff endpoints require token
        assert c.post("/api/op/scale/approve").status_code == 401
        assert c.post("/api/op/scale/tare").status_code == 401

        token = c.post("/api/staff/login", json={"pin": "135790"}).json()["token"]
        headers = {"X-Staff-Token": token}
        assert c.post("/api/op/scale/approve", headers=headers).status_code == 200
        assert c.get("/api/op/state", headers=headers).json()["session"]["scale"]["status"] == "ok"

        # Match simulator weight and tare
        c.post("/api/sim/scale/match")
        assert c.post("/api/op/scale/tare", headers=headers).status_code == 200
    sys.modules.pop("cashlane.server", None)

    # Simulator scale routes return 404 when CASHLANE_SIMULATOR=off
    s_off = server_app(tmp_path, monkeypatch, simulator="off")
    with TestClient(s_off.app) as c:
        assert c.post("/api/sim/scale/match").status_code == 404
        assert c.post("/api/sim/scale/weight", json={"grams": 100}).status_code == 404
    sys.modules.pop("cashlane.server", None)


def test_scale_french_translations(tmp_path):
    for msg in [
        "No bagging scale is connected.",
        "Bagging scale fault. Staff assistance needed.",
        "Please place all scanned items in the bagging area.",
        "Unexpected item in the bagging area. Please remove it or call staff.",
        "Own bag can only be tared before scanning items.",
        "Place your own bag on the bagging area first.",
        "Bag is too heavy to tare automatically. Please ask staff for help.",
        "Own bag registered. You can start scanning.",
        "Bagging weight approved by staff.",
    ]:
        assert has_french(msg), msg
    assert fr_staff("Bagging scale: Bagging scale overloaded") == "Balance d'ensachage : Balance d'ensachage en surcharge"
    assert fr_staff("Unexpected weight in bagging area (+250 g)") == "Poids inattendu en zone d'ensachage (+250 g)"
    assert fr("Bagging weight approved by staff.") != "Bagging weight approved by staff."

import asyncio
import importlib
import json
import shutil
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from cashlane.devices import SimBaggingScale, SimCardTerminal, SimCashAcceptor, SimDispenser
from cashlane.emulators.escpos import PrinterEmu
from cashlane.i18n import fr, has_french
from cashlane.lane import Lane, LaneError, NFC_LIMIT_CENTS
from cashlane.printer import EscPosPrinter

CATALOG = Path(__file__).resolve().parent.parent / "data" / "catalog.json"
OIL = "2000000000091"       # €7.99, 5.5% food VAT
SOAP = "2000000000145"      # €1.99, 20% standard VAT
TPAPER = "2000000000152"    # €6.49, 20% standard VAT


def run(coro):
    return asyncio.run(coro)


def make_lane(tmp_path, with_printer=False):
    shutil.copy(CATALOG, tmp_path / "catalog.json")
    emu = None
    printer = None
    if with_printer:
        emu = PrinterEmu()
        emu.start()
        printer = EscPosPrinter(emu.host_end)
    lane = Lane(
        tmp_path,
        SimCashAcceptor(speed=0),
        SimDispenser(speed=0),
        SimCardTerminal(speed=0),
        printer=printer,
    )
    return lane, emu


def server_app(tmp_path, monkeypatch):
    shutil.copy(CATALOG, tmp_path / "catalog.json")
    monkeypatch.setenv("CASHLANE_DATA", str(tmp_path))
    monkeypatch.setenv("CASHLANE_DEVICES", "simulated")
    monkeypatch.setenv("CASHLANE_STAFF_PIN", "135790")
    monkeypatch.setenv("CASHLANE_SIMULATOR", "on")
    monkeypatch.setenv("CASHLANE_SCALE", "on")
    sys.modules.pop("cashlane.server", None)
    return importlib.import_module("cashlane.server")


def test_vat_breakdown_exact_centimes_mixed_rates(tmp_path):
    async def go():
        lane, _ = make_lane(tmp_path)
        await lane.scan(OIL)      # 799c @ 5.5%
        await lane.scan(SOAP)     # 199c @ 20%
        await lane.scan(TPAPER)   # 649c @ 20% -> 20% bucket = 848c
        vat = lane.session.vat_summary
        assert vat["ttc"] == 799 + 199 + 649
        assert vat["ht"] + vat["vat"] == vat["ttc"]
        assert len(vat["rates"]) == 2
        r55, r20 = vat["rates"]
        assert r55["bps"] == 550 and r55["ht"] + r55["vat"] == 799
        assert r20["bps"] == 2000 and r20["ht"] + r20["vat"] == 848
        assert r55["ht"] + r20["ht"] == vat["ht"]
        assert r55["vat"] + r20["vat"] == vat["vat"]

    run(go())


def test_escpos_receipt_includes_vat_and_card_method(tmp_path):
    async def go():
        lane, emu = make_lane(tmp_path, with_printer=True)
        # French receipt by default
        await lane.scan(OIL)
        await lane.scan(SOAP)
        await lane.pay_card(method="nfc")
        await asyncio.sleep(0.05)
        text_fr = emu.receipts[-1]
        assert "Total HT" in text_fr and "Total TVA" in text_fr
        assert "TVA 5,5%" in text_fr and "TVA 20%" in text_fr
        assert "Carte (NFC" in text_fr
        assert all(len(line) <= 42 for line in text_fr.splitlines())

        # English receipt with EMV + PIN
        await lane.new_session()
        await lane.set_lang("en")
        await lane.scan(OIL)
        await lane.pay_card(method="emv_pin", pin="1234")
        await asyncio.sleep(0.05)
        text_en = emu.receipts[-1]
        assert "Subtotal (ex. VAT)" in text_en and "Total VAT" in text_en
        assert "VAT 5.5%" in text_en
        assert "Card (EMV" in text_en
        assert all(len(line) <= 42 for line in text_en.splitlines())

        tx = json.loads((tmp_path / "transactions.jsonl").read_text(encoding="utf-8").splitlines()[-1])
        assert tx["card_method"] == "emv_pin"
        assert tx["vat"]["ht"] + tx["vat"]["vat"] == tx["total"]
        await emu.stop()

    run(go())


def test_cb_card_nfc_limit_and_emv_pin_rules(tmp_path):
    async def go():
        lane, _ = make_lane(tmp_path)
        assert NFC_LIMIT_CENTS == 5000

        # Basket <= €50.00 allows NFC
        await lane.scan(OIL)  # €7.99
        await lane.pay_card(method="nfc")
        assert lane.session.state == "done" and lane.session.card_method == "nfc"

        # Basket > €50.00 rejects NFC and requires valid 4-digit PIN
        await lane.new_session()
        for _ in range(7):
            await lane.scan(OIL)  # 7 * 7.99 = €55.93
        assert lane.session.total == 5593

        with pytest.raises(LaneError, match="Contactless limit"):
            await lane.pay_card(method="nfc")

        for bad_pin in (None, "", "123", "12345", "12a4"):
            with pytest.raises(LaneError, match="4-digit card PIN"):
                await lane.pay_card(method="emv_pin", pin=bad_pin)

        # Valid 4-digit PIN succeeds
        await lane.pay_card(method="emv_pin", pin="4829")
        assert lane.session.state == "done" and lane.session.card_method == "emv_pin"

        # Legacy auto mode still works > €50.00
        await lane.new_session()
        for _ in range(7):
            await lane.scan(OIL)
        await lane.pay_card()
        assert lane.session.state == "done" and lane.session.card_method == "emv_pin"

    run(go())


def test_card_api_enforces_nfc_limit_and_pin(tmp_path, monkeypatch):
    s = server_app(tmp_path, monkeypatch)
    with TestClient(s.app) as c:
        for _ in range(7):
            c.post("/api/scan", json={"code": OIL})
        c.post("/api/sim/scale/match")

        # NFC over €50.00 rejected synchronously with 409
        r_nfc = c.post("/api/pay/card", json={"method": "nfc"})
        assert r_nfc.status_code == 409
        assert "50,00 €" in r_nfc.json()["detail"]["fr"]

        # Bad PIN rejected with 409
        r_bad = c.post("/api/pay/card", json={"method": "emv_pin", "pin": "12"})
        assert r_bad.status_code == 409

        # State includes vat and nfc_limit
        st = c.get("/api/state").json()
        assert st["session"]["nfc_limit"] == 5000
        assert st["session"]["vat"]["ht"] + st["session"]["vat"]["vat"] == st["session"]["total"]

        # Valid EMV + PIN accepted
        r_ok = c.post("/api/pay/card", json={"method": "emv_pin", "pin": "2468"})
        assert r_ok.status_code == 200
    sys.modules.pop("cashlane.server", None)


def test_leclerc_card_and_vat_french_translations():
    for msg in [
        "Contactless limit is €50.00. Please insert your card and enter your PIN.",
        "Please enter a valid 4-digit card PIN.",
        "Unknown card payment method.",
    ]:
        assert has_french(msg), msg
        assert fr(msg) != msg

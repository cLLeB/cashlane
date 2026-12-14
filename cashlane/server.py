"""HTTP + WebSocket front for the lane.

Run:  .venv\\Scripts\\python -m cashlane.server   then open
  http://localhost:8400/          customer screen (with hardware simulator)
  http://localhost:8400/operator  staff screen
"""

import asyncio
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import APIRouter, Depends, FastAPI, Header, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .devices import SimBaggingScale, SimCardTerminal, SimCashAcceptor, SimDispenser
from .lane import VOUCHER_PREFIX, Lane, LaneError
from .emulated import EmulatedMachine
from .emulators.escpos import PrinterEmu
from .printer import EscPosPrinter
from .inventory import Inventory
from .profiles import DEFAULT_PROFILE, PROFILES
from .i18n import fr
from .staff import StaffAuth

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "static"


DATA = Path(os.environ.get("CASHLANE_DATA", ROOT / "data"))
DEVICES = os.environ.get("CASHLANE_DEVICES", "simulated")  # or "emulated"
machine: EmulatedMachine | None = None


def _build_scale() -> SimBaggingScale | None:
    if os.environ.get("CASHLANE_SCALE", "on").lower() in ("off", "0", "false", "no"):
        return None
    return SimBaggingScale()


def build_lane(data_dir: Path) -> Lane:
    profile = PROFILES[os.environ.get("CASHLANE_PROFILE", DEFAULT_PROFILE)]
    return Lane(data_dir, SimCashAcceptor(), SimDispenser(), SimCardTerminal(),
                profile=profile, scale=_build_scale())


async def build_emulated_lane(data_dir: Path) -> Lane:
    """The lane on real drivers talking to byte level device emulators."""
    global machine
    # No note payout in the emulated build (NV9 class validator).
    profile = PROFILES[os.environ.get("CASHLANE_PROFILE", "nv9_8_hoppers")]
    if any(d >= 500 for d in profile.recyclable):
        raise SystemExit("emulated devices need a profile without note recycling")
    inventory = Inventory(data_dir / "inventory.json", profile)
    machine = EmulatedMachine(inventory)
    await machine.start()
    return Lane(data_dir, machine.acceptor, machine.dispenser, SimCardTerminal(),
                profile=profile, inventory=inventory, scale=_build_scale())


lane: Lane | None = None if DEVICES == "emulated" else build_lane(DATA)


printer_emu = PrinterEmu()


@asynccontextmanager
async def lifespan(_: FastAPI):
    global lane
    if DEVICES == "emulated":
        lane = await build_emulated_lane(DATA)
    printer_emu.start()
    lane.printer = EscPosPrinter(printer_emu.host_end)
    if what := await lane.recover():
        print(f"[cashlane] recovered: {what}")
    yield
    await printer_emu.stop()
    if machine:
        await machine.stop()


app = FastAPI(title="CashLane", lifespan=lifespan)
class FreshStatic(StaticFiles):
    """Kiosks stay open for days: always revalidate so updates show up."""

    def file_response(self, *args, **kwargs):
        resp = super().file_response(*args, **kwargs)
        resp.headers["Cache-Control"] = "no-cache"
        return resp


app.mount("/static", FreshStatic(directory=STATIC), name="static")


class Code(BaseModel):
    code: str


class Qty(BaseModel):
    code: str
    qty: int


class Piece(BaseModel):
    denom: int
    fake: bool = False


class Refill(BaseModel):
    denom: int
    count: int


class Flag(BaseModel):
    on: bool


class Weight(BaseModel):
    grams: int


class CardPay(BaseModel):
    method: str = "auto"
    pin: str | None = None


async def run(coro):
    try:
        await coro
    except LaneError as e:
        raise HTTPException(409, {"en": str(e), "fr": fr(str(e))})
    return lane.customer_view()


NO_CACHE = {"Cache-Control": "no-cache"}


@app.get("/")
async def kiosk():
    return FileResponse(STATIC / "kiosk.html", headers=NO_CACHE)


@app.get("/operator")
async def operator():
    return FileResponse(STATIC / "operator.html", headers=NO_CACHE)


@app.get("/demo")
async def demo():
    """3D demonstration of the machine, driving the real lane."""
    return FileResponse(STATIC / "demo.html", headers=NO_CACHE)


# The simulator (its panel, /api/sim/* and the 3D demo) is open to anyone
# who can reach the server, which is right for a demonstration but wrong
# for a lane in a shop: set CASHLANE_SIMULATOR=off there.
SIMULATOR = os.environ.get("CASHLANE_SIMULATOR", "on").lower() not in ("off", "0", "false", "no")


@app.middleware("http")
async def simulator_gate(request, call_next):
    if not SIMULATOR and (request.url.path.startswith("/api/sim/") or request.url.path == "/demo"):
        return Response(status_code=404)
    return await call_next(request)


@app.get("/api/state")
async def state():
    return lane.customer_view()


@app.get("/api/catalog")
async def catalog():
    return lane.catalog


# customer --------------------------------------------------------------
@app.post("/api/scan")
async def scan(body: Code):
    return await run(lane.scan(body.code))


class Lang(BaseModel):
    lang: str


@app.post("/api/lang")
async def set_lang(body: Lang):
    await lane.set_lang(body.lang)
    return {"lang": lane.session.lang}


@app.post("/api/qty")
async def qty(body: Qty):
    return await run(lane.set_qty(body.code, body.qty))


@app.post("/api/pay/cash")
async def pay_cash():
    return await run(lane.pay_cash())


@app.post("/api/pay/card")
async def pay_card(body: CardPay | None = None):
    method = body.method if body else "auto"
    pin = body.pin if body else None
    # Card authorisation takes a few seconds; answer now, updates follow on the socket.
    async def go():
        try:
            await lane.pay_card(method=method, pin=pin)
        except LaneError:
            pass
    if lane.session.state not in ("scanning", "cash") or lane.session.remaining == 0:
        raise HTTPException(409, {"en": "Nothing to pay by card", "fr": fr("Nothing to pay by card")})
    try:
        if lane.session.state == "scanning":
            lane.check_scale_ready()
        lane.validate_card_payment(lane.session.remaining, method, pin)
    except LaneError as e:
        raise HTTPException(409, {"en": str(e), "fr": fr(str(e))})
    asyncio.create_task(go())
    return lane.customer_view()


@app.post("/api/scale/own-bag")
async def scale_own_bag():
    return await run(lane.use_own_bag())


@app.post("/api/pay/finish")
async def finish():
    return await run(lane.finish_without_payment())


@app.post("/api/back")
async def back():
    return await run(lane.back_to_cart())


@app.post("/api/cancel")
async def cancel():
    return await run(lane.cancel())


@app.post("/api/new")
async def new():
    return await run(lane.new_session())


# simulated hardware ----------------------------------------------------
@app.post("/api/sim/insert")
async def sim_insert(body: Piece):
    if machine:
        if not machine.insert(body.denom, body.fake):
            await lane._on_reject(body.denom, "The note slot is shut or busy. Wait a moment.")
    else:
        asyncio.create_task(lane.acceptor.insert(body.denom, body.fake))
    return {"ok": True}


@app.post("/api/sim/jam")
async def sim_jam(body: Flag):
    if machine:
        if body.on:
            machine.jam_next_payout()
    else:
        lane.dispenser.jam_next = body.on
    await lane.broadcast()
    return lane.customer_view()


@app.get("/api/sim/receipt")
async def sim_receipt():
    return {"text": printer_emu.receipts[-1] if printer_emu.receipts else "",
            "qr": printer_emu.receipt_qr[-1] if printer_emu.receipt_qr else [],
            "count": len(printer_emu.receipts), "paper": printer_emu.paper}


@app.get("/api/qr.svg")
async def qr_svg(code: str):
    """A real, scannable QR code for a voucher, for printing on a laptop."""
    if not code.startswith(VOUCHER_PREFIX) or len(code) > 32:
        raise HTTPException(400, "not a voucher code")
    import io

    import qrcode
    import qrcode.image.svg
    buf = io.BytesIO()
    qrcode.make(code, image_factory=qrcode.image.svg.SvgPathImage, box_size=10, border=2).save(buf)
    return Response(buf.getvalue(), media_type="image/svg+xml")


@app.post("/api/sim/paper")
async def sim_paper(body: Flag):
    printer_emu.paper = body.on
    return {"paper": printer_emu.paper}


@app.post("/api/sim/card")
async def sim_card(body: Flag):
    lane.card.mode = "approve" if body.on else "decline"
    await lane.broadcast()
    return lane.customer_view()


@app.get("/api/sim/inside")
async def sim_inside():
    """What a demonstration shows inside the machine: hopper levels, cashbox,
    faults and the latest activity lines."""
    inv = lane.inventory.snapshot()
    return {
        "profile": inv["profile"],
        "recyclers": inv["recyclers"],
        "cashbox": inv["cashbox"],
        "cashbox_value": inv["cashbox_value"],
        "fault": lane.dispenser.fault,
        "events": lane.events[-12:][::-1],
        "log": {k: lane.log_status[k] for k in ("ok", "records")},
    }


@app.post("/api/sim/clear-fault")
async def sim_clear_fault():
    """The demonstration's stand in for a member of staff clearing a jam."""
    return await run(lane.clear_fault())


@app.post("/api/sim/scale/weight")
async def sim_scale_weight(body: Weight):
    if isinstance(lane.scale, SimBaggingScale):
        await lane.scale.set_weight(body.grams)
    return lane.customer_view()


@app.post("/api/sim/scale/delta")
async def sim_scale_delta(body: Weight):
    if isinstance(lane.scale, SimBaggingScale):
        await lane.scale.add_weight(body.grams)
    return lane.customer_view()


@app.post("/api/sim/scale/match")
async def sim_scale_match():
    if isinstance(lane.scale, SimBaggingScale):
        st = lane.scale_status()
        if st:
            await lane.scale.set_weight(lane.scale.tare_grams + st["expected_g"])
    return lane.customer_view()


@app.post("/api/sim/scale/clear")
async def sim_scale_clear():
    if isinstance(lane.scale, SimBaggingScale):
        await lane.scale.set_weight(0)
    return lane.customer_view()


@app.post("/api/sim/scale/fault")
async def sim_scale_fault(body: Flag):
    if isinstance(lane.scale, SimBaggingScale):
        await lane.scale.set_fault("Bagging scale load cell fault" if body.on else None)
    return lane.customer_view()


# staff -----------------------------------------------------------------
staff = StaffAuth(DATA / "staff.json")


def require_staff(x_staff_token: str | None = Header(default=None)) -> None:
    if not staff.check(x_staff_token):
        raise HTTPException(401, {"en": "Staff sign in needed", "fr": "Connexion du personnel nécessaire"})


class Pin(BaseModel):
    pin: str


@app.post("/api/staff/login")
async def staff_login(body: Pin):
    token = staff.login(body.pin)
    if not token:
        wait = staff.locked_seconds
        detail = ({"en": f"Too many tries. Wait {wait} s.", "fr": f"Trop d'essais. Attendez {wait} s."}
                  if wait else {"en": "Wrong PIN", "fr": "Code PIN incorrect"})
        raise HTTPException(429 if wait else 401, detail)
    lane._log("Staff signed in", fr="Personnel connecté")
    return {"token": token}


@app.post("/api/staff/logout")
async def staff_logout(x_staff_token: str | None = Header(default=None)):
    if x_staff_token:
        staff.logout(x_staff_token)
    return {"ok": True}


op = APIRouter(prefix="/api/op", dependencies=[Depends(require_staff)])


@op.get("/check")
async def op_check():
    return {"ok": True}


@op.get("/state")
async def op_state():
    return lane.snapshot()


@op.post("/refill")
async def op_refill(body: Refill):
    snap = await run(lane.refill(body.denom, body.count))
    if machine:
        machine.sync_hoppers(lane.inventory)
    return snap


@op.post("/float")
async def op_float():
    snap = await run(lane.load_float())
    if machine:
        machine.sync_hoppers(lane.inventory)
    return snap


@op.post("/empty-cashbox")
async def op_empty():
    return await run(lane.empty_cashbox())


@op.post("/clear-fault")
async def op_clear():
    return await run(lane.clear_fault())


@op.post("/scale/approve")
async def op_scale_approve():
    return await run(lane.approve_scale_weight())


@op.post("/scale/tare")
async def op_scale_tare():
    return await run(lane.staff_tare_scale())


app.include_router(op)


async def _stream(socket: WebSocket, staff_feed: bool) -> None:
    q = lane.subscribe(staff=staff_feed)
    try:
        await socket.send_json(lane.snapshot() if staff_feed else lane.customer_view())
        while True:
            await socket.send_json(await q.get())
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        lane.unsubscribe(q)


@app.websocket("/ws")
async def ws(socket: WebSocket):
    """Customer feed: the sale in progress only."""
    await socket.accept()
    await _stream(socket, staff_feed=False)


@app.websocket("/ws/staff")
async def ws_staff(socket: WebSocket):
    """Staff feed. The first message must be {"token": "..."}; it is not
    put in the URL so it never ends up in logs or browser history."""
    await socket.accept()
    try:
        hello = await asyncio.wait_for(socket.receive_json(), 5)
    except (asyncio.TimeoutError, WebSocketDisconnect, ValueError):
        await socket.close(code=4401)
        return
    if not staff.check(hello.get("token") if isinstance(hello, dict) else None):
        await socket.send_json({"error": "unauthorised"})
        await socket.close(code=4401)
        return
    await _stream(socket, staff_feed=True)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("PORT", 8400)))

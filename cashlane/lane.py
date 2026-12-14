"""One self checkout lane: cart, payment, change, and what the screens see.

The rules that make cash work without a cashier:

1. The machine only takes a note or coin it can give change for. Before
   every insert it works out, from what is really in its recyclers,
   which pieces it could still take, and inhibits the rest on the
   validator. The screen shows that list, so nobody pushes in a €50 the
   machine would have to spit back.
2. Cash and card mix. Put in what cash you have and pay the rest by card.
3. A jam or an empty hopper never strands the customer. Whatever change
   could not come out is printed as a voucher code, redeemable at any
   lane by scanning it.
"""

import asyncio
import json
import os
import secrets
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .audit import seal, verify
from .change import make_change
from .devices import BaggingScale, CardTerminal, CashAcceptor, CashDispenser
from .i18n import fr, fr_staff
from .inventory import Inventory
from .money import fmt, fmt_fr, label, value
from .printer import EscPosPrinter, sale_receipt
from .profiles import Profile

VOUCHER_PREFIX = "CL-"
NFC_LIMIT_CENTS = 5000

# What the lane is busy doing, in words a customer understands.
BUSY_EN = {
    "scanning": "the basket is still open",
    "cash": "a cash payment is in progress",
    "card": "a card payment is in progress",
    "dispensing": "change is being paid out",
    "done": "this sale is finished",
}


def pieces_text(pieces: dict[int, int]) -> str:
    """{200: 2, 10: 1} -> '2 × €2 + 1 × 10c'"""
    return " + ".join(f"{n} × {label(d)}" for d, n in sorted(pieces.items(), reverse=True) if n)
WHY_FR = {
    "change could not be paid": "monnaie non rendue",
    "refund could not be paid": "remboursement non rendu",
    "voucher larger than basket": "bon supérieur au panier",
    "power lost during payout": "coupure pendant le rendu",
    "cash arrived outside payment": "espèces reçues hors paiement",
}


@dataclass
class Session:
    id: str
    state: str = "scanning"  # scanning, cash, card, dispensing, done
    items: list[dict] = field(default_factory=list)
    cash_in: list[int] = field(default_factory=list)
    card_paid: int = 0
    card_ref: str | None = None
    card_method: str | None = None
    vouchers_in: list[dict] = field(default_factory=list)
    change_due: int = 0
    change_given: dict[int, int] = field(default_factory=dict)
    rounding_gift: int = 0  # cents paid above what was owed (round up policy)
    lang: str = "fr"        # the customer's language, for the receipt
    voucher_out: dict | None = None
    cancelled: bool = False
    started: float = field(default_factory=time.time)
    scale_offset_g: int = 0
    scale_overrides: int = 0

    @property
    def total(self) -> int:
        return sum(i["price"] * i["qty"] for i in self.items)

    @property
    def cash_total(self) -> int:
        return sum(self.cash_in)

    @property
    def voucher_total(self) -> int:
        return sum(v["amount"] for v in self.vouchers_in)

    @property
    def paid(self) -> int:
        return self.cash_total + self.card_paid + self.voucher_total

    @property
    def remaining(self) -> int:
        return max(0, self.total - self.paid)

    @property
    def vat_summary(self) -> dict:
        by_rate: dict[int, int] = {}
        for i in self.items:
            bps = int(i.get("vat_bps", 2000))
            by_rate[bps] = by_rate.get(bps, 0) + i["price"] * i["qty"]
        rates = []
        sum_ht = 0
        sum_vat = 0
        for bps in sorted(by_rate):
            ttc = by_rate[bps]
            ht = round(ttc * 10000 / (10000 + bps))
            vat = ttc - ht
            sum_ht += ht
            sum_vat += vat
            rates.append({"bps": bps, "ht": ht, "vat": vat, "ttc": ttc})
        return {"ht": sum_ht, "vat": sum_vat, "ttc": self.total, "rates": rates}


class LaneError(Exception):
    pass


class Lane:
    SCALE_MESSAGES = frozenset({
        "Bagging scale fault. Staff assistance needed.",
        "Unexpected item in the bagging area. Please remove it or call staff.",
        "Please place all scanned items in the bagging area.",
    })

    def __init__(self, data_dir: Path, acceptor: CashAcceptor, dispenser: CashDispenser,
                 card: CardTerminal, lane_id: str = "Lane 1", profile: Profile | None = None,
                 inventory: Inventory | None = None, printer: EscPosPrinter | None = None,
                 journal: bool = True, scale: BaggingScale | None = None,
                 scale_tolerance_g: int = 35, scale_tolerance_pct: float = 0.05,
                 own_bag_max_g: int = 500):
        self.journal_enabled = journal  # simulations switch it off for speed
        self.printer = printer
        self.printer_fault: str | None = None
        self.lane_id = lane_id
        self.data_dir = data_dir
        data_dir.mkdir(parents=True, exist_ok=True)
        self.inventory = inventory or Inventory(data_dir / "inventory.json", profile)
        self.profile = self.inventory.profile
        self.acceptor, self.dispenser, self.card = acceptor, dispenser, card
        acceptor.on_credit = self._on_credit
        acceptor.on_reject = self._on_reject
        acceptor.escrow_check = self.can_accept
        self.scale = scale
        self.scale_tolerance_g = scale_tolerance_g
        self.scale_tolerance_pct = scale_tolerance_pct
        self.own_bag_max_g = own_bag_max_g
        if scale is not None:
            scale.on_weight = self._on_scale_weight

        self.catalog = json.loads((data_dir / "catalog.json").read_text(encoding="utf-8"))
        self._by_code = {p.get("barcode") or p["code"]: p for p in self.catalog}
        self._vouchers_path = data_dir / "vouchers.json"
        self.vouchers: dict[str, dict] = (
            json.loads(self._vouchers_path.read_text()) if self._vouchers_path.exists() else {}
        )
        self._tx_path = data_dir / "transactions.jsonl"
        # Checked once at start. If broken, selling continues (new records
        # chain onto the last good one) and the staff screen shows it.
        self.log_status = verify(self._tx_path)
        self._journal_path = data_dir / "session.json"
        self.recovery_alert: str | None = None

        self.session = Session(id=self._new_id())
        self.events: list[dict] = []
        self.message: dict | None = None
        self._msg_seq = 0
        self._listeners: set[asyncio.Queue] = set()
        self._lock = asyncio.Lock()

    # ------------------------------------------------------------------
    # helpers
    @staticmethod
    def _new_id() -> str:
        return time.strftime("%Y%m%d-%H%M%S") + "-" + secrets.token_hex(2)

    def _log(self, text: str, level: str = "info", fr: str | None = None) -> None:
        """Activity line for the staff screen, in English and French."""
        self.events.append({"ts": time.time(), "text": text, "text_fr": fr or fr_staff(text), "level": level})
        del self.events[:-80]

    def _say(self, text: str, level: str = "info") -> None:
        self._msg_seq += 1
        self.message = {"id": self._msg_seq, "text": text, "text_fr": fr(text), "level": level}

    def _require(self, *states: str) -> None:
        if self.session.state not in states:
            raise LaneError(f"Not possible right now: {BUSY_EN[self.session.state]}.")

    # ------------------------------------------------------------------
    # live updates
    def subscribe(self, staff: bool = False) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=50)
        q.staff = staff  # type: ignore[attr-defined]
        self._listeners.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self._listeners.discard(q)

    async def broadcast(self) -> None:
        self._journal()
        if not self._listeners:
            return
        full = self.snapshot()
        public = self.customer_view(full)
        for q in list(self._listeners):
            if q.full():
                q.get_nowait()
            q.put_nowait(full if q.staff else public)

    # What the customer screen may see: the sale in progress, never stock,
    # takings, alerts or the activity log.
    CUSTOMER_KEYS = ("lane", "session", "accepted_now", "message", "devices")

    def customer_view(self, full: dict | None = None) -> dict:
        full = full or self.snapshot()
        return {k: full[k] for k in self.CUSTOMER_KEYS}

    # ------------------------------------------------------------------
    # the core rule
    def can_accept(self, denom: int) -> bool:
        """Could the machine take this piece right now and still give change?"""
        s = self.session
        if s.state != "cash" or denom not in self.acceptor.accepted:
            return False
        due = s.remaining
        if due <= 0:
            return False
        if denom <= due:
            return True
        if self.dispenser.fault:
            return False  # cannot pay anything out until staff clear it
        return self.plan_change(denom - due, optimal=False) is not None

    def plan_change(self, amount: int, optimal: bool = True) -> tuple[dict[int, int], int] | None:
        """Pieces to pay `amount`, plus any round up gift the policy allows."""
        stock = self.inventory.dispensable()
        for extra in range(self.profile.round_up_max + 1):
            plan = make_change(amount + extra, stock, optimal=optimal)
            if plan is not None:
                return plan, extra
        return None

    def accepted_now(self) -> list[dict]:
        return [{"denom": d, "ok": self.can_accept(d)} for d in sorted(self.acceptor.accepted, reverse=True)]

    async def _refresh_allowed(self) -> None:
        await self.acceptor.set_allowed({d for d in self.acceptor.accepted if self.can_accept(d)})

    # ------------------------------------------------------------------
    # cart
    async def scan(self, code: str) -> None:
        code = code.strip()
        async with self._lock:
            self._require("scanning")
            if code.upper().startswith(VOUCHER_PREFIX):
                self._redeem_voucher(code.upper())
            else:
                product = self._by_code.get(code)
                if not product:
                    self._say(f"Unknown item ({code}). Please ask for help.", "error")
                    self._log(f"Unknown barcode {code}", "warn", fr=f"Code-barres inconnu {code}")
                else:
                    for item in self.session.items:
                        if item["code"] == code:
                            item["qty"] += 1
                            break
                    else:
                        self.session.items.append({"code": code, "name": product["name"],
                                                   "name_fr": product.get("name_fr", product["name"]),
                                                   "price": product["price"],
                                                   "weight_g": int(product.get("weight_g", 0)),
                                                   "skip_scale": bool(product.get("skip_scale", False)),
                                                   "vat_bps": int(product.get("vat_bps", 2000)),
                                                   "qty": 1})
                    self.message = None
        await self.broadcast()

    async def set_qty(self, code: str, qty: int) -> None:
        async with self._lock:
            self._require("scanning")
            items = self.session.items
            for item in items:
                if item["code"] == code:
                    item["qty"] = max(0, min(qty, 99))
            self.session.items = [i for i in items if i["qty"] > 0]
        await self.broadcast()

    def _redeem_voucher(self, code: str) -> None:
        v = self.vouchers.get(code)
        if not v or v["used"]:
            self._say("This voucher is not valid or was already used.", "error")
            return
        if any(x["code"] == code for x in self.session.vouchers_in):
            return
        self.session.vouchers_in.append({"code": code, "amount": v["amount"]})
        self._say(f"Voucher {code} applied: {fmt(v['amount'])}.", "ok")

    def _issue_voucher(self, amount: int, why: str) -> dict:
        code = VOUCHER_PREFIX + secrets.token_hex(4).upper()
        v = {"code": code, "amount": amount, "why": why, "used": False, "issued": time.time()}
        self.vouchers[code] = v
        self._vouchers_path.write_text(json.dumps(self.vouchers, indent=1))
        self._log(f"Voucher {code} for {fmt(amount)} given to the customer ({why})", "warn",
                  fr=f"Bon {code} de {fmt_fr(amount)} remis au client ({WHY_FR.get(why, why)})")
        return v

    # ------------------------------------------------------------------
    # bagging area security scale
    def scale_status(self) -> dict | None:
        if self.scale is None:
            return None
        items_expected_g = sum(
            0 if i.get("skip_scale") else int(i.get("weight_g", 0)) * i["qty"]
            for i in self.session.items
        )
        expected_g = max(0, items_expected_g + self.session.scale_offset_g)
        measured_g = self.scale.grams
        diff_g = measured_g - expected_g
        tolerance_g = (
            self.scale_tolerance_g
            if expected_g == 0
            else max(self.scale_tolerance_g, int(round(expected_g * self.scale_tolerance_pct)))
        )
        if self.scale.fault:
            status = "fault"
        elif abs(diff_g) <= tolerance_g:
            status = "ok"
        elif diff_g < -tolerance_g:
            status = "missing"
        else:
            status = "unexpected"
        return {
            "enabled": True,
            "status": status,
            "locked": status != "ok",
            "expected_g": expected_g,
            "items_expected_g": items_expected_g,
            "measured_g": measured_g,
            "raw_g": self.scale.raw_grams,
            "tare_g": self.scale.tare_grams,
            "diff_g": diff_g,
            "tolerance_g": tolerance_g,
            "overrides": self.session.scale_overrides,
            "fault": self.scale.fault,
        }

    def check_scale_ready(self) -> None:
        if self.scale is None or self.session.state != "scanning":
            return
        st = self.scale_status()
        assert st is not None
        if st["status"] == "fault":
            raise LaneError("Bagging scale fault. Staff assistance needed.")
        if st["status"] == "missing":
            raise LaneError("Please place all scanned items in the bagging area.")
        if st["status"] == "unexpected":
            raise LaneError("Unexpected item in the bagging area. Please remove it or call staff.")

    async def _on_scale_weight(self, _grams: int) -> None:
        async with self._lock:
            st = self.scale_status()
            if st is None:
                return
            if self.session.state == "scanning":
                if st["status"] == "fault":
                    self._say("Bagging scale fault. Staff assistance needed.", "error")
                    fault_msg = self.scale.fault or "unknown fault"
                    self._log(f"Bagging scale fault: {fault_msg}", "error",
                              fr=f"Panne de la balance d'ensachage : {fr_staff(fault_msg)}")
                elif st["status"] == "unexpected":
                    self._say("Unexpected item in the bagging area. Please remove it or call staff.", "warn")
                    self._log(f"Unexpected weight in bagging area (+{st['diff_g']} g)", "warn",
                              fr=f"Poids inattendu en zone d'ensachage (+{st['diff_g']} g)")
                elif st["status"] == "ok" and self.message and self.message["text"] in self.SCALE_MESSAGES:
                    self.message = None
        await self.broadcast()

    async def use_own_bag(self) -> None:
        async with self._lock:
            self._require("scanning")
            if self.scale is None:
                raise LaneError("No bagging scale is connected.")
            if self.session.items:
                raise LaneError("Own bag can only be tared before scanning items.")
            if self.scale.fault:
                raise LaneError("Bagging scale fault. Staff assistance needed.")
            if self.scale.grams <= 0:
                raise LaneError("Place your own bag on the bagging area first.")
            if self.scale.grams > self.own_bag_max_g:
                raise LaneError("Bag is too heavy to tare automatically. Please ask staff for help.")
            bag_g = self.scale.grams
            await self.scale.tare()
            self.session.scale_offset_g = 0
            self._log(f"Customer tared own bag ({bag_g} g)",
                      fr=f"Sac personnel taré ({bag_g} g)")
            self._say("Own bag registered. You can start scanning.", "ok")
        await self.broadcast()

    async def approve_scale_weight(self) -> None:
        async with self._lock:
            if self.scale is None:
                raise LaneError("No bagging scale is connected.")
            if self.scale.fault:
                raise LaneError("Bagging scale fault. Staff assistance needed.")
            before = self.scale_status()
            assert before is not None
            self.session.scale_offset_g = self.scale.grams - before["items_expected_g"]
            self.session.scale_overrides += 1
            self._say("Bagging weight approved by staff.", "ok")
            self._log(
                f"Staff approved bagging weight ({self.scale.grams} g vs {before['expected_g']} g expected)",
                "warn",
                fr=f"Poids en zone d'ensachage validé par le personnel ({self.scale.grams} g au lieu de {before['expected_g']} g attendus)",
            )
        await self.broadcast()

    async def staff_tare_scale(self) -> None:
        async with self._lock:
            if self.scale is None:
                raise LaneError("No bagging scale is connected.")
            if self.scale.fault:
                raise LaneError("Bagging scale fault. Staff assistance needed.")
            before_g = self.scale.raw_grams
            await self.scale.tare()
            self.session.scale_offset_g = 0
            if self.message and self.message["text"] in self.SCALE_MESSAGES:
                self.message = None
            self._log(f"Staff tared bagging scale at {before_g} g",
                      fr=f"Le personnel a taré la balance d'ensachage à {before_g} g")
        await self.broadcast()

    # ------------------------------------------------------------------
    # paying
    async def pay_cash(self) -> None:
        async with self._lock:
            self._require("scanning")
            if not self.session.items:
                raise LaneError("Scan an item first")
            if self.session.remaining == 0:
                raise LaneError("Nothing left to pay")
            self.check_scale_ready()
            self.session.state = "cash"
            self.message = None
            await self._refresh_allowed()
            await self.acceptor.enable()
            self._log(f"Cash payment started, {fmt(self.session.remaining)} due",
                      fr=f"Paiement en espèces commencé, {fmt_fr(self.session.remaining)} à payer")
        await self.broadcast()

    def validate_card_payment(self, amount: int, method: str = "auto", pin: str | None = None) -> str:
        """Enforce French CB rules: NFC <= 50.00 EUR, EMV chip + 4-digit PIN above."""
        if method == "auto":
            return "nfc" if amount <= NFC_LIMIT_CENTS else "emv_pin"
        if method == "nfc":
            if amount > NFC_LIMIT_CENTS:
                raise LaneError("Contactless limit is €50.00. Please insert your card and enter your PIN.")
            return "nfc"
        if method == "emv_pin":
            if not (isinstance(pin, str) and len(pin) == 4 and pin.isdigit()):
                raise LaneError("Please enter a valid 4-digit card PIN.")
            return "emv_pin"
        raise LaneError("Unknown card payment method.")

    async def pay_card(self, method: str = "auto", pin: str | None = None) -> None:
        async with self._lock:
            self._require("scanning", "cash")
            s = self.session
            if not s.items or s.remaining == 0:
                raise LaneError("Nothing to pay")
            if s.state == "scanning":
                self.check_scale_ready()
            amount = s.remaining
            resolved_method = self.validate_card_payment(amount, method, pin)
            came_from = s.state
            await self.acceptor.disable()
            s.state = "card"
            self.message = None
            self._log(f"Card payment of {fmt(amount)} started", fr=f"Paiement par carte de {fmt_fr(amount)} commencé")
        await self.broadcast()

        ok, ref = await self.card.charge(amount)

        async with self._lock:
            if ok:
                s.card_paid += amount
                s.card_ref = ref
                s.card_method = resolved_method
                mode_en = "NFC" if resolved_method == "nfc" else "EMV + PIN"
                mode_fr = "Sans contact NFC" if resolved_method == "nfc" else "Puce EMV + PIN"
                self._log(f"Card approved {fmt(amount)} ({mode_en}, {ref})", "ok",
                          fr=f"Carte acceptée {fmt_fr(amount)} ({mode_fr}, {ref})")
                await self._finish()
            else:
                s.state = came_from
                self._say(f"{ref}. Try again, or use another way to pay.", "error")
                self._log(f"Card declined for {fmt(amount)}", "warn", fr=f"Carte refusée pour {fmt_fr(amount)}")
                if came_from == "cash":
                    await self._refresh_allowed()
                    await self.acceptor.enable()
        await self.broadcast()

    async def finish_without_payment(self) -> None:
        """When vouchers already cover the whole basket."""
        async with self._lock:
            self._require("scanning")
            if not self.session.items or self.session.remaining:
                raise LaneError("Something is still left to pay")
            self.check_scale_ready()
            await self._finish()
        await self.broadcast()

    async def back_to_cart(self) -> None:
        """Leave the cash screen before putting any money in."""
        async with self._lock:
            self._require("cash")
            if self.session.cash_in:
                raise LaneError("Cash already inserted. Pay the rest or cancel for a refund.")
            await self.acceptor.disable()
            self.session.state = "scanning"
        await self.broadcast()

    async def _on_credit(self, denom: int) -> None:
        async with self._lock:
            s = self.session
            if s.state != "cash":
                # Should not happen (validator disabled), but never lose money.
                self.inventory.deposit(denom)
                v = self._issue_voucher(denom, "cash arrived outside payment")
                self._say(f"Unexpected {label(denom)} kept. Voucher {v['code']} issued.", "warn")
            else:
                where = self.inventory.deposit(denom)
                s.cash_in.append(denom)
                self.message = None
                place_en = "kept for change" if where == "recycler" else "put in the cashbox"
                place_fr = "gardé pour la monnaie" if where == "recycler" else "mis au coffre"
                change = s.paid - s.total
                if s.remaining:
                    then_en, then_fr = f"{fmt(s.remaining)} still to pay", f"reste {fmt_fr(s.remaining)} à payer"
                elif change > 0:
                    then_en, then_fr = f"paid in full, {fmt(change)} change due", f"payé, {fmt_fr(change)} de monnaie à rendre"
                else:
                    then_en, then_fr = "paid in full, no change due", "payé, pas de monnaie à rendre"
                self._log(f"{label(denom)} accepted ({place_en}): {then_en}",
                          fr=f"{label(denom)} accepté ({place_fr}) : {then_fr}")
                if s.remaining == 0:
                    await self._finish()
                else:
                    await self._refresh_allowed()
        await self.broadcast()

    async def _on_reject(self, denom: int | None, reason: str) -> None:
        self._say(reason, "warn")
        what_en = label(denom) if denom else "Unrecognised piece"
        what_fr = label(denom) if denom else "Pièce non reconnue"
        if self.session.state != "cash":
            # Say plainly why: nobody is paying cash at this moment.
            self._log(f"{what_en} handed back: no cash payment open (it arrived after the sale ended "
                      "or before paying started)", "warn",
                      fr=f"{what_fr} rendu : aucun paiement en espèces en cours (arrivé après la fin "
                         "de la vente ou avant le début du paiement)")
        else:
            self._log(f"{what_en} handed back: {reason}", "warn", fr=f"{what_fr} rendu : {fr(reason)}")
        await self.broadcast()

    async def _finish(self) -> None:
        """Called with the lock held, once everything is paid."""
        s = self.session
        await self.acceptor.disable()
        overpay = s.paid - s.total
        # Vouchers are applied before any cash or card, so only they can
        # exceed the basket on their own. That part is never paid as cash.
        voucher_excess = max(0, s.voucher_total - s.total)
        cash_change = overpay - voucher_excess
        s.change_due = cash_change

        shortfall = 0
        if cash_change > 0:
            s.state = "dispensing"
            await self.broadcast()
            shortfall = await self._pay_out(cash_change)

        owed = shortfall + voucher_excess
        if owed:
            why = "change could not be paid" if shortfall else "voucher larger than basket"
            s.voucher_out = self._issue_voucher(owed, why)
        for v in s.vouchers_in:
            self.vouchers[v["code"]]["used"] = True
        if s.vouchers_in:
            self._vouchers_path.write_text(json.dumps(self.vouchers, indent=1))

        s.state = "done"
        self._record()
        en, fr_ = self._sale_summary()
        self._log(en, "ok", fr=fr_)
        await self._print_receipt()

    def _sale_summary(self) -> tuple[str, str]:
        """One line telling the whole sale: total, how it was paid, what came back."""
        s = self.session
        paid_en, paid_fr = [], []
        if s.voucher_total:
            paid_en.append(f"{fmt(s.voucher_total)} by voucher")
            paid_fr.append(f"{fmt_fr(s.voucher_total)} par bon")
        if s.cash_total:
            paid_en.append(f"{fmt(s.cash_total)} cash")
            paid_fr.append(f"{fmt_fr(s.cash_total)} en espèces")
        if s.card_paid:
            paid_en.append(f"{fmt(s.card_paid)} card")
            paid_fr.append(f"{fmt_fr(s.card_paid)} par carte")
        en = f"Sale {s.id} finished: total {fmt(s.total)}, paid {' + '.join(paid_en) or 'nothing'}"
        fr_ = f"Vente {s.id} terminée : total {fmt_fr(s.total)}, payé {' + '.join(paid_fr) or 'rien'}"
        given = value(s.change_given)
        if given:
            en += f", change {fmt(given)}"
            fr_ += f", monnaie rendue {fmt_fr(given)}"
        if s.voucher_out:
            en += f", voucher {fmt(s.voucher_out['amount'])}"
            fr_ += f", bon de {fmt_fr(s.voucher_out['amount'])}"
        return en, fr_

    async def _print_receipt(self) -> None:
        if not self.printer:
            return
        paper = await self.printer.paper_ok()
        if paper is False or paper is None:
            self.printer_fault = "Receipt printer out of paper" if paper is False else "Receipt printer not answering"
            self._log(self.printer_fault, "error")
            if self.session.voucher_out:
                self._say(f"Printer problem: please note your voucher code {self.session.voucher_out['code']}.", "warn")
            return
        self.printer_fault = None
        await self.printer.print(sale_receipt(self.session, self.lane_id, self.session.lang))

    async def _pay_out(self, amount: int) -> int:
        """Dispense `amount` from the recyclers. Returns what could not be paid."""
        s = self.session
        planned = self.plan_change(amount)
        if planned is None:
            self._log(f"Could not make {fmt(amount)} from stock", "error",
                      fr=f"Impossible de rendre {fmt_fr(amount)} avec le stock")
            return amount
        plan, extra = planned
        if extra:
            self._log(f"Rounded change up by {extra}c (no exact coins)",
                      fr=f"Monnaie arrondie de {extra}c en faveur du client (pas de pièces exactes)")
        # Take it off the books before paying: if the machine dies halfway,
        # nothing is counted twice.
        self.inventory.withdraw(plan)
        given = await self.dispenser.dispense(plan)
        undelivered = {d: n - given.get(d, 0) for d, n in plan.items() if n - given.get(d, 0) > 0}
        if undelivered:
            # Pieces that never left the hopper are still inside it.
            self.inventory.put_back(undelivered)
        for d, n in given.items():
            s.change_given[d] = s.change_given.get(d, 0) + n
        paid = value(given)
        if paid:
            self._log(f"Change paid out: {fmt(paid)} ({pieces_text(given)})",
                      fr=f"Monnaie rendue : {fmt_fr(paid)} ({pieces_text(given)})")
        if undelivered:
            fault = self.dispenser.fault or "unknown fault"
            missing = max(0, amount - paid)
            self._log(f"Change stopped part way, {fmt(missing)} not paid: {fault}", "error",
                      fr=f"Rendu arrêté en cours de route, {fmt_fr(missing)} non rendus : {fr_staff(fault)}")
        s.rounding_gift += max(0, paid - amount)
        return max(0, amount - paid)

    async def cancel(self) -> None:
        async with self._lock:
            s = self.session
            if s.state == "scanning":
                if s.vouchers_in or s.items:
                    s.items, s.vouchers_in = [], []
                    s.scale_offset_g = 0
                    s.scale_overrides = 0
                    self._log("Basket cleared", fr="Panier vidé")
                    self.message = None
            elif s.state == "cash":
                await self.acceptor.disable()
                s.cancelled = True
                refund = s.cash_total
                s.change_due = refund
                if refund:
                    s.state = "dispensing"
                    await self.broadcast()
                    short = await self._pay_out(refund)
                    if short:
                        s.voucher_out = self._issue_voucher(short, "refund could not be paid")
                s.state = "done"
                self._record()
                self._log(f"Sale {s.id} cancelled, {fmt(refund)} refunded", "warn",
                          fr=f"Vente {s.id} annulée, {fmt_fr(refund)} remboursés")
                await self._print_receipt()
            else:
                raise LaneError(f"Cannot cancel right now: {BUSY_EN[s.state]}.")
        await self.broadcast()

    async def set_lang(self, lang: str) -> None:
        if lang in ("fr", "en"):
            self.session.lang = lang
            self._journal()

    async def new_session(self) -> None:
        async with self._lock:
            self._require("done")
            self.session = Session(id=self._new_id())
            self.message = None
            if self.scale and hasattr(self.scale, "reset"):
                await self.scale.reset()
        await self.broadcast()

    def _record(self) -> None:
        s = self.session
        tx = {
            "id": s.id, "lane": self.lane_id, "ts": time.time(), "cancelled": s.cancelled,
            "items": s.items, "total": s.total, "vat": s.vat_summary,
            "cash_in": s.cash_in, "card_paid": s.card_paid,
            "card_ref": s.card_ref, "card_method": s.card_method, "vouchers_in": s.vouchers_in,
            "change_due": s.change_due, "change_given": {str(k): v for k, v in s.change_given.items()},
            "voucher_out": s.voucher_out["code"] if s.voucher_out else None,
            "rounding_gift": s.rounding_gift,
            "bagging_weight_g": self.scale.grams if self.scale else None,
            "scale_overrides": s.scale_overrides,
        }
        self.today()  # make sure today's totals are loaded before adding to them
        tx = seal(tx, self.log_status["last"])
        with self._tx_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(tx, ensure_ascii=False) + "\n")
        self.log_status["last"] = tx["hash"]
        self.log_status["records"] += 1
        self._count_tx(tx)

    # ------------------------------------------------------------------
    # staff
    async def refill(self, denom: int, count: int) -> None:
        async with self._lock:
            added = self.inventory.refill(denom, count)
            self._log(f"Staff added {added} x {label(denom)}", fr=f"Le personnel a ajouté {added} x {label(denom)}")
            if self.session.state == "cash":
                await self._refresh_allowed()
        await self.broadcast()

    async def load_float(self) -> None:
        async with self._lock:
            self.inventory.load_standard_float()
            self._log("Staff loaded the standard float", fr="Le personnel a remis le fonds standard")
            if self.session.state == "cash":
                await self._refresh_allowed()
        await self.broadcast()

    async def empty_cashbox(self) -> None:
        async with self._lock:
            taken = self.inventory.empty_cashbox()
            self._log(f"Staff emptied the cashbox: {fmt(taken)}", fr=f"Le personnel a vidé le coffre : {fmt_fr(taken)}")
        await self.broadcast()

    # ------------------------------------------------------------------
    # crash recovery
    def _journal(self) -> None:
        """Save the sale in progress so a power cut cannot lose it."""
        if not self.journal_enabled:
            return
        tmp = self._journal_path.with_suffix(".tmp")
        data = asdict(self.session)
        data["change_given"] = {str(k): v for k, v in data["change_given"].items()}
        tmp.write_text(json.dumps(data))
        os.replace(tmp, self._journal_path)  # atomic: old or new, never half

    async def recover(self) -> str | None:
        """Call once at start. Returns what was done, if anything."""
        if not self._journal_path.exists():
            return None
        try:
            data = json.loads(self._journal_path.read_text())
            data["change_given"] = {int(k): v for k, v in data["change_given"].items()}
            old = Session(**data)
        except (ValueError, TypeError, KeyError):
            return None
        what = what_fr = None
        async with self._lock:
            if old.state == "scanning" and (old.items or old.vouchers_in):
                self.session = old
                what = f"Restored basket of sale {old.id}"
                what_fr = f"Panier de la vente {old.id} restauré"
            elif old.state == "cash":
                self.session = old
                await self._refresh_allowed()
                await self.acceptor.enable()
                self._say("Sorry for the wait. Your payment is still here: carry on.", "info")
                if old.cash_total:
                    what = f"Resumed cash payment of sale {old.id} ({fmt(old.cash_total)} already in)"
                    what_fr = f"Paiement en espèces de la vente {old.id} repris ({fmt_fr(old.cash_total)} déjà insérés)"
                else:
                    what = f"Resumed cash payment of sale {old.id} (nothing inserted yet)"
                    what_fr = f"Paiement en espèces de la vente {old.id} repris (rien d'inséré pour l'instant)"
            elif old.state == "card":
                # The card may or may not have been charged: staff must look.
                old.state = "cash" if old.cash_in else "scanning"
                self.session = old
                if old.state == "cash":
                    await self._refresh_allowed()
                    await self.acceptor.enable()
                self.recovery_alert = (f"Power lost during a card payment on sale {old.id}. "
                                       "Check the card terminal before the customer pays again.")
                what = self.recovery_alert
            elif old.state == "dispensing":
                # Coins were taken off the books before payout; we cannot know
                # how many really came out. Give the customer the benefit.
                self.session = old
                unconfirmed = old.change_due - value(old.change_given)
                if unconfirmed > 0:
                    old.voucher_out = self._issue_voucher(unconfirmed, "power lost during payout")
                old.state = "done"
                self._record()
                self.recovery_alert = (f"Power lost while paying change on sale {old.id}. "
                                       "Count the hoppers and correct the levels.")
                what = self.recovery_alert
            if what:
                self._log(what, "warn" if old.state != "done" else "error", fr=what_fr)
        await self.broadcast()
        return what

    async def clear_fault(self) -> None:
        async with self._lock:
            self.recovery_alert = None
            await self.dispenser.clear_fault()
            if self.scale:
                await self.scale.clear_fault()
            self._log("Staff cleared the dispenser fault", fr="Le personnel a marqué les pannes comme traitées")
            if self.session.state == "cash":
                await self._refresh_allowed()
        await self.broadcast()

    def today(self) -> dict:
        """Today's totals, kept in memory; read from the log once per day."""
        day = time.strftime("%Y-%m-%d")
        if getattr(self, "_today_day", None) != day:
            self._today_day = day
            self._today = {"count": 0, "sales": 0, "cash": 0, "card": 0, "cancelled": 0}
            start = time.mktime(time.localtime()[:3] + (0, 0, 0, 0, 0, -1))
            if self._tx_path.exists():
                for line in self._tx_path.read_text(encoding="utf-8").splitlines():
                    tx = json.loads(line)
                    if tx["ts"] >= start:
                        self._count_tx(tx)
        return dict(self._today)

    def _count_tx(self, tx: dict) -> None:
        t = self._today
        if tx["cancelled"]:
            t["cancelled"] += 1
            return
        t["count"] += 1
        t["sales"] += tx["total"]
        t["card"] += tx["card_paid"]
        t["cash"] += sum(tx["cash_in"]) - sum(int(d) * n for d, n in tx["change_given"].items())

    # ------------------------------------------------------------------
    def snapshot(self) -> dict:
        s = self.session
        alerts = self.inventory.alerts()
        if self.dispenser.fault:
            alerts.insert(0, {"level": "error", "denom": None, "kind": "fault",
                              "text": "Change payout: " + self.dispenser.fault})
        if self.recovery_alert:
            alerts.insert(0, {"level": "error", "denom": None, "kind": "fault", "text": self.recovery_alert})
        if not self.log_status["ok"]:
            alerts.insert(0, {"level": "error", "denom": None, "kind": "fault",
                              "text": f"Sales log tampered or damaged at line {self.log_status['bad_line']}: "
                                      f"{self.log_status['why']}"})
        if self.printer_fault:
            alerts.insert(0, {"level": "error", "denom": None, "kind": "fault", "text": self.printer_fault})
        if acc_fault := getattr(self.acceptor, "fault", None):
            alerts.insert(0, {"level": "error", "denom": None, "kind": "fault", "text": acc_fault})
        if self.scale and self.scale.fault:
            alerts.insert(0, {"level": "error", "denom": None, "kind": "fault",
                              "text": "Bagging scale: " + self.scale.fault})
        elif self.scale and s.state in ("scanning", "cash", "card"):
            st = self.scale_status()
            if st and st["status"] == "unexpected":
                alerts.insert(0, {
                    "level": "error", "denom": None, "kind": "scale",
                    "text": f"Unexpected weight in bagging area (+{st['diff_g']} g)",
                    "text_fr": f"Poids inattendu en zone d'ensachage (+{st['diff_g']} g)",
                })
        for a in alerts:
            if a["kind"] == "fault":
                a["text_fr"] = fr_staff(a["text"])
        return {
            "lane": self.lane_id,
            "session": {
                "id": s.id, "state": s.state, "lang": s.lang, "items": s.items, "total": s.total,
                "vat": s.vat_summary,
                "cash_in": s.cash_in, "cash_total": s.cash_total, "card_paid": s.card_paid,
                "card_method": s.card_method, "nfc_limit": NFC_LIMIT_CENTS,
                "vouchers_in": s.vouchers_in, "paid": s.paid, "remaining": s.remaining,
                "change_due": s.change_due,
                "change_given": [{"denom": d, "count": n} for d, n in sorted(s.change_given.items(), reverse=True)],
                "voucher_out": s.voucher_out, "cancelled": s.cancelled, "rounding_gift": s.rounding_gift,
                "scale": self.scale_status(),
            },
            "accepted_now": self.accepted_now() if s.state == "cash" else [],
            "message": self.message,
            "inventory": self.inventory.snapshot(),
            "alerts": alerts,
            "events": self.events[-40:][::-1],
            "devices": {
                "acceptor_enabled": self.acceptor.enabled,
                "dispenser_fault": self.dispenser.fault,
                "dispenser_fault_fr": fr_staff(self.dispenser.fault) if self.dispenser.fault else None,
                "dispenser_jam_next": getattr(self.dispenser, "jam_next", False),
                "card_mode": getattr(self.card, "mode", None),
                "scale_fault": self.scale.fault if self.scale else None,
                "scale_fault_fr": fr_staff(self.scale.fault) if (self.scale and self.scale.fault) else None,
            },
            "today": self.today(),
            "log": {k: self.log_status[k] for k in ("ok", "records", "why")},
        }

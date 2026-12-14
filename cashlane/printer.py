"""Receipt printing: ESC/POS bytes for an 80 mm thermal printer.

Commands used are the common Epson ESC/POS set (TM-T20 class printers
and most clones): ESC @ init, ESC t code page, ESC a align, ESC E bold,
GS ! size, GS ( k QR code, GS V cut, DLE EOT 4 paper status. Check the
exact model's manual for the code page number before going live: here
page 19 = CP858, which has the euro sign at 0xD5.
"""

import time

from .link import Link
from .money import fmt, label

ESC, GS, DLE = 0x1B, 0x1D, 0x10
WIDTH = 42          # characters per line, font A on 80 mm paper
CODEPAGE_CP858 = 19


def _enc(text: str) -> bytes:
    return text.encode("cp858", errors="replace")


class Receipt:
    """Builds the byte stream for one receipt."""

    def __init__(self) -> None:
        self.out = bytearray([ESC, 0x40, ESC, 0x74, CODEPAGE_CP858])

    def align(self, where: str) -> "Receipt":
        self.out += bytes([ESC, 0x61, {"left": 0, "center": 1, "right": 2}[where]])
        return self

    def bold(self, on: bool) -> "Receipt":
        self.out += bytes([ESC, 0x45, int(on)])
        return self

    def size(self, w: int = 1, h: int = 1) -> "Receipt":
        self.out += bytes([GS, 0x21, (w - 1) << 4 | (h - 1)])
        return self

    def line(self, text: str = "") -> "Receipt":
        self.out += _enc(text) + b"\n"
        return self

    def pair(self, left: str, right: str) -> "Receipt":
        room = WIDTH - len(right) - 1
        return self.line(left[:room].ljust(room) + " " + right)

    def rule(self) -> "Receipt":
        return self.line("-" * WIDTH)

    def qr(self, data: str, module: int = 6) -> "Receipt":
        d = data.encode("ascii")
        n = len(d) + 3
        self.out += bytes([GS, 0x28, 0x6B, 4, 0, 0x31, 0x41, 0x32, 0])          # model 2
        self.out += bytes([GS, 0x28, 0x6B, 3, 0, 0x31, 0x43, module])           # module size
        self.out += bytes([GS, 0x28, 0x6B, 3, 0, 0x31, 0x45, 0x31])             # error level M
        self.out += bytes([GS, 0x28, 0x6B, n & 0xFF, n >> 8, 0x31, 0x50, 0x30]) + d  # store
        self.out += bytes([GS, 0x28, 0x6B, 3, 0, 0x31, 0x51, 0x30])             # print
        return self

    def cut(self) -> bytes:
        self.out += b"\n\n\n" + bytes([GS, 0x56, 0x42, 0])  # feed and partial cut
        return bytes(self.out)


RECEIPT_TEXT = {
    "en": {"shop": "CashLane demo shop", "sale": "Sale", "cancelled": "PAYMENT CANCELLED", "total": "TOTAL",
           "ht": "Subtotal (ex. VAT)", "vat": "Total VAT", "vat_rate": "VAT", "ht_short": "ex.",
           "voucher": "Voucher", "cash": "Cash", "card": "Card", "card_nfc": "NFC", "card_emv": "EMV",
           "refund": "Refund", "change": "Change",
           "rounded": "  incl. rounded up in your favour", "voucher_title": "CHANGE VOUCHER",
           "voucher_use": "Scan at any lane or show at the service desk", "thanks": "Thank you!"},
    "fr": {"shop": "CashLane magasin de démo", "sale": "Vente", "cancelled": "PAIEMENT ANNULÉ", "total": "TOTAL",
           "ht": "Total HT", "vat": "Total TVA", "vat_rate": "TVA", "ht_short": "HT",
           "voucher": "Bon", "cash": "Espèces", "card": "Carte", "card_nfc": "NFC", "card_emv": "EMV",
           "refund": "Remboursement", "change": "Monnaie rendue",
           "rounded": "  dont arrondi en votre faveur", "voucher_title": "BON DE MONNAIE",
           "voucher_use": "À scanner à une caisse ou à l'accueil", "thanks": "Merci de votre visite !"},
}


def _rate_text(bps: int, lang: str) -> str:
    pct = f"{bps / 100:.2f}".rstrip("0").rstrip(".")
    if lang == "fr":
        pct = pct.replace(".", ",")
    return pct + "%"


def money_text(cents: int, lang: str) -> str:
    """'7,99 €' in French, '€7.99' in English."""
    if lang == "fr":
        return f"{cents // 100},{cents % 100:02d} €"
    return fmt(cents)


def sale_receipt(s, lane_id: str, lang: str = "fr") -> bytes:
    lang = lang if lang in RECEIPT_TEXT else "fr"
    T = RECEIPT_TEXT[lang]
    m = lambda c: money_text(c, lang)  # noqa: E731
    name = lambda i: i.get("name_fr", i["name"]) if lang == "fr" else i["name"]  # noqa: E731
    r = Receipt().align("center").bold(True).size(2, 2).line(T["shop"]).size().bold(False)
    if lang == "fr" and lane_id.startswith("Lane "):
        lane_id = "Caisse " + lane_id[5:]
    r.line(f"{lane_id}  {time.strftime('%d/%m/%Y %H:%M')}").line(f"{T['sale']} {s.id}").align("left").rule()
    if s.cancelled:
        r.align("center").bold(True).line(T["cancelled"]).bold(False).align("left")
    else:
        for i in s.items:
            r.pair(f"{i['qty']} x {name(i)}", m(i["price"] * i["qty"]))
        r.rule().bold(True).size(1, 2).pair(T["total"], m(s.total)).size().bold(False).rule()
        vat = s.vat_summary
        for g in vat["rates"]:
            rate_txt = _rate_text(g["bps"], lang)
            r.pair(f"{T['vat_rate']} {rate_txt} ({T['ht_short']} {m(g['ht'])})", m(g["vat"]))
        r.pair(T["ht"], m(vat["ht"]))
        r.pair(T["vat"], m(vat["vat"]))
        r.rule()
    for v in s.vouchers_in:
        r.pair(f"{T['voucher']} {v['code']}", m(v["amount"]))
    if s.cash_in:
        r.pair(T["cash"], m(s.cash_total))
        r.line("  " + " ".join(label(d) for d in s.cash_in))
    if s.card_paid:
        method = getattr(s, "card_method", None)
        mode_tag = T["card_nfc"] if method == "nfc" else (T["card_emv"] if method == "emv_pin" else "")
        ref_txt = f"{mode_tag} {s.card_ref}".strip()
        r.pair(f"{T['card']} ({ref_txt})", m(s.card_paid))
    given = sum(d * n for d, n in s.change_given.items())
    if s.change_due or given:
        r.pair(T["refund"] if s.cancelled else T["change"], m(given))
    if s.rounding_gift:
        r.pair(T["rounded"], m(s.rounding_gift))
    if s.voucher_out:
        v = s.voucher_out
        r.rule().align("center").bold(True).line(T["voucher_title"]).size(2, 2).line(m(v["amount"]))
        r.size().line(v["code"]).bold(False).qr(v["code"])
        r.line(T["voucher_use"]).align("left")
    return r.align("center").line().line(T["thanks"]).cut()

class EscPosPrinter:
    """Sends receipts to a printer over a link and reads paper status."""

    def __init__(self, link: Link) -> None:
        self.link = link

    async def paper_ok(self) -> bool | None:
        await self.link.drain_input()
        await self.link.write(bytes([DLE, 0x04, 4]))
        reply = await self.link.read(0.3)
        if not reply:
            return None  # printer not answering
        return not reply[0] & 0x60  # bits 5 and 6: paper end

    async def print(self, data: bytes) -> None:
        await self.link.write(data)

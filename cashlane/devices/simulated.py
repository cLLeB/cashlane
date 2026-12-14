"""Software stand ins for the hardware, driven from the simulator panel.

Timings roughly follow real devices: a note takes about a second to
validate and stack, a coin a fraction of that, a hopper pays a few
coins per second.
"""

import asyncio
import random

from ..money import COINS, is_note, label
from .base import BaggingScale, CardTerminal, CashAcceptor, CashDispenser

NOTE_VALIDATE_S = 0.6
NOTE_STACK_S = 0.3
COIN_VALIDATE_S = 0.2
PAYOUT_PER_PIECE_S = 0.12
CARD_S = 1.8


class SimCashAcceptor(CashAcceptor):
    # €200 and €500 notes are deliberately not recognised, like most
    # retail validators.
    accepted = frozenset({10000, 5000, 2000, 1000, 500, *COINS})

    def __init__(self, speed: float = 1.0) -> None:
        super().__init__()
        self._enabled = False
        self._allowed: set[int] = set()
        self._lock = asyncio.Lock()
        self.speed = speed

    @property
    def enabled(self) -> bool:
        return self._enabled

    async def enable(self) -> None:
        self._enabled = True

    async def disable(self) -> None:
        self._enabled = False

    async def set_allowed(self, denoms: set[int]) -> None:
        self._allowed = set(denoms) & self.accepted

    async def insert(self, denom: int, fake: bool = False) -> None:
        """A customer pushes a note or drops a coin in."""
        async with self._lock:  # the slot takes one piece at a time
            if not self._enabled:
                await self._reject(denom, "The machine is not taking cash right now.")
                return
            await asyncio.sleep((NOTE_VALIDATE_S if is_note(denom) else COIN_VALIDATE_S) * self.speed)
            if fake:
                await self._reject(None, "Not recognised. Please take it back.")
                return
            if denom not in self.accepted:
                await self._reject(denom, "This machine does not take this note.")
                return
            if denom not in self._allowed or not self._enabled:
                await self._reject(denom, "Not enough change in the machine for this one.")
                return
            if is_note(denom):
                # Escrow: the host gets a last say before the note is stacked.
                if self.escrow_check and not self.escrow_check(denom):
                    await self._reject(denom, "Not enough change in the machine for this one.")
                    return
                await asyncio.sleep(NOTE_STACK_S * self.speed)
            if self.on_credit:
                await self.on_credit(denom)

    async def _reject(self, denom: int | None, reason: str) -> None:
        if self.on_reject:
            await self.on_reject(denom, reason)


class SimDispenser(CashDispenser):
    def __init__(self, speed: float = 1.0) -> None:
        self.jam_next = False
        self._fault: str | None = None
        self.speed = speed

    @property
    def fault(self) -> str | None:
        return self._fault

    async def clear_fault(self) -> None:
        self._fault = None
        self.jam_next = False

    async def dispense(self, pieces: dict[int, int]) -> dict[int, int]:
        out: dict[int, int] = {}
        if self._fault:
            return out
        queue = [d for d, n in sorted(pieces.items(), reverse=True) for _ in range(n)]
        jam_at = len(queue) // 2 if self.jam_next else None
        for i, d in enumerate(queue):
            if i == jam_at:
                self._fault = f"Hopper {label(d)} jammed"
                self.jam_next = False
                break
            await asyncio.sleep(PAYOUT_PER_PIECE_S * self.speed)
            out[d] = out.get(d, 0) + 1
        return out


class SimCardTerminal(CardTerminal):
    def __init__(self, speed: float = 1.0) -> None:
        self.mode = "approve"  # or "decline"
        self.speed = speed

    async def charge(self, amount: int) -> tuple[bool, str]:
        await asyncio.sleep(CARD_S * self.speed)
        if self.mode == "decline":
            return False, "Card declined"
        return True, f"AUTH{random.randint(100000, 999999)}"


class SimBaggingScale(BaggingScale):
    """Simulated bagging-area load-cell scale."""

    def __init__(self, max_grams: int = 30000) -> None:
        super().__init__()
        self._raw_grams = 0
        self._tare_grams = 0
        self._fault: str | None = None
        self.max_grams = max_grams

    @property
    def raw_grams(self) -> int:
        return self._raw_grams

    @property
    def tare_grams(self) -> int:
        return self._tare_grams

    @property
    def grams(self) -> int:
        return self._raw_grams - self._tare_grams

    @property
    def fault(self) -> str | None:
        return self._fault

    async def set_weight(self, raw_grams: int) -> None:
        self._raw_grams = max(0, int(raw_grams))
        if self._raw_grams > self.max_grams:
            self._fault = "Bagging scale overloaded"
        if self.on_weight:
            await self.on_weight(self.grams)

    async def add_weight(self, delta_grams: int) -> None:
        await self.set_weight(max(0, self._raw_grams + int(delta_grams)))

    async def tare(self) -> None:
        self._tare_grams = self._raw_grams

    async def set_fault(self, reason: str | None) -> None:
        self._fault = reason
        if self.on_weight:
            await self.on_weight(self.grams)

    async def clear_fault(self) -> None:
        self._fault = None
        if self._raw_grams > self.max_grams:
            self._raw_grams = 0

    async def reset(self) -> None:
        self._raw_grams = 0
        self._tare_grams = 0

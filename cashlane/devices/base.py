"""Device interfaces. The checkout logic only talks to these.

Today the simulators in simulated.py implement them. With hardware, a
driver per device implements the same methods and nothing else changes:

- Note validator (for example ITL NV9 / NV10): eSSP over USB serial.
  It enables or inhibits each note channel, holds a note in escrow, and
  waits for the host to stack it or return it. That maps directly onto
  set_allowed() and the escrow_check callback below.
- Coin validator (for example Comestero RM5, Microcoin): ccTalk.
  It has a per-coin inhibit mask; an inhibited coin falls back out to
  the customer. No escrow for coins.
- Change payout (coin hoppers, note recycler): ccTalk / eSSP payout
  commands. It must report exactly what it paid, since a jam can stop it
  halfway.
- Card terminal: the payment provider's SDK or a standard protocol
  (for example nexo / ZVT / OPI), called with an amount, returns
  approved or declined.
"""

from abc import ABC, abstractmethod
from typing import Awaitable, Callable

CreditCallback = Callable[[int], Awaitable[None]]
RejectCallback = Callable[[int | None, str], Awaitable[None]]
EscrowCheck = Callable[[int], bool]
ScaleCallback = Callable[[int], Awaitable[None]]


class CashAcceptor(ABC):
    """Takes notes and coins in."""

    accepted: frozenset[int]  # every denomination the hardware can recognise

    def __init__(self) -> None:
        self.on_credit: CreditCallback | None = None
        self.on_reject: RejectCallback | None = None
        self.escrow_check: EscrowCheck | None = None

    @abstractmethod
    async def enable(self) -> None: ...

    @abstractmethod
    async def disable(self) -> None: ...

    @abstractmethod
    async def set_allowed(self, denoms: set[int]) -> None:
        """Inhibit every denomination not in `denoms`."""

    @property
    @abstractmethod
    def enabled(self) -> bool: ...


class CashDispenser(ABC):
    """Pays notes and coins out."""

    @abstractmethod
    async def dispense(self, pieces: dict[int, int]) -> dict[int, int]:
        """Try to pay `pieces`. Returns what actually came out."""

    @property
    @abstractmethod
    def fault(self) -> str | None: ...

    @abstractmethod
    async def clear_fault(self) -> None: ...


class CardTerminal(ABC):
    @abstractmethod
    async def charge(self, amount: int) -> tuple[bool, str]:
        """Returns (approved, reference or decline reason)."""


class BaggingScale(ABC):
    """Load-cell security scale under the bagging area."""

    def __init__(self) -> None:
        self.on_weight: ScaleCallback | None = None

    @property
    @abstractmethod
    def grams(self) -> int:
        """Net measured weight in grams (raw minus tare)."""

    @property
    @abstractmethod
    def raw_grams(self) -> int:
        """Gross measured weight in grams before tare."""

    @property
    @abstractmethod
    def tare_grams(self) -> int:
        """Active tare offset in grams."""

    @property
    @abstractmethod
    def fault(self) -> str | None: ...

    @abstractmethod
    async def tare(self) -> None: ...

    @abstractmethod
    async def clear_fault(self) -> None: ...

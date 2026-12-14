# Limits and next steps

**English** · [Français](fr/11-limites-et-suite.md)

What this proof of concept does **not** do yet, so nobody mistakes it for a finished product.

## Not tested on real devices

The drivers are built from the published protocols and tested against emulators that follow them. They have not yet met a real note validator, coin validator, hopper or printer. The items in [Not yet confirmed](07-devices-and-protocols.md#not-yet-confirmed) must be checked on the real parts.

## Not built yet

| Gap | Why it matters | Next step |
| --- | --- | --- |
| Card terminal | Card payments are simulated. | Integrate the chosen payment provider's terminal SDK behind `CardTerminal`. |
| eSSP encryption | Needed only for a note recycler (`full_recycler` build). | Key exchange and AES layer in `protocols/ssp.py`. |
| Hopper cipher codes | Some hoppers refuse to pay without one. | Add per model once the hopper is chosen. |
| Time model is a guess | The seconds per step in the day simulation are rough. | Time real people at a real or mock lane and put the figures in `Assumptions`. |
| One lane per server | Shops have several lanes and one staff view. | A shared back office listing lanes. |
| No weighing, bagging area scale, age checks, promotions or VAT on receipts | Standard in real self checkouts. | Bagging area security scale (`SimBaggingScale`, own-bag tare, staff override) and French VAT (5.5% / 20% HT/TVA/TTC) + CB NFC/PIN rules are now built; real load-cell driver, age checks, and promotions remain next steps. |
| Till certification | A shop in France needs NF525 (or equivalent) certified till software. | The sealed log is the base mechanism; certification is a separate process. |

## Paused on request

* **LTspice:** the ccTalk bus signal (open collector line with pull up, cable capacitance, several devices) and the 12 V supply under hopper motor start current.
* **KiCad:** an interface board: 12 V input, 5 V for the computer, ccTalk interface, connectors and fuses for the validator and hoppers.

## Suggested order from here

1. Review the software and [the day simulation](04-day-simulation.md) results.
2. Choose the build and buy the note validator first (it is the most valuable to test), then the coin validator and hoppers.
3. Swap the emulator links for serial ports and repeat the driver test scenarios on the real units.
4. Resume the circuit work in LTspice and KiCad.
5. Add the card terminal.

# HTTP and WebSocket API

**English** · [Français](fr/09-api.md)

The screens use only these. Requests and answers are JSON. Amounts are cents.

Errors from the checkout come back as HTTP **409** with `{"detail": {"en": "...", "fr": "..."}}`. Staff endpoints without a valid token answer **401**, also with both languages.

## Pages

| Method | Path | Returns |
| --- | --- | --- |
| GET | `/` | Customer screen |
| GET | `/operator` | Staff screen |
| GET | `/demo` | 3D demonstration |
| GET | `/static/...` | Scripts, styles |

## Customer

All return the new snapshot unless noted.

| Method | Path | Body | Does |
| --- | --- | --- | --- |
| GET | `/api/state` | | Current customer view (see below). |
| POST | `/api/lang` | `{"lang": "en"}` | The customer's language (`fr` or `en`), used for the receipt. |
| GET | `/api/catalog` | | The product list. |
| POST | `/api/scan` | `{"code": "2000000000015"}` | Adds an item, or applies a voucher code starting `CL-`. |
| POST | `/api/qty` | `{"code": "...", "qty": 2}` | Sets a quantity (0 removes). |
| POST | `/api/pay/cash` | | Opens the cash screen. |
| POST | `/api/pay/card` | `{"method": "auto" \| "nfc" \| "emv_pin", "pin": "1234"}` (optional) | Starts a card payment for what is left (`nfc` ≤ €50.00, `emv_pin` + 4-digit `pin` required above). Answers at once; the result arrives on the WebSocket. |
| POST | `/api/scale/own-bag` | | Tares a customer's own bag (≤ 500 g) before scanning. |
| POST | `/api/pay/finish` | | Finishes a basket fully paid by vouchers. |
| POST | `/api/back` | | Leaves the cash screen (only before any cash). |
| POST | `/api/cancel` | | Clears the basket, or cancels a cash payment and refunds. |
| POST | `/api/new` | | Starts the next customer after a finished sale. |

## Hardware simulator

Only for the simulator panel.

| Method | Path | Body | Does |
| --- | --- | --- | --- |
| POST | `/api/sim/insert` | `{"denom": 2000, "fake": false}` | A customer puts a piece in. |
| POST | `/api/sim/jam` | `{"on": true}` | Jams the next payout. |
| POST | `/api/sim/card` | `{"on": false}` | Next card declined (`true` approves). |
| POST | `/api/sim/paper` | `{"on": false}` | Receipt paper out (`true` loads it). |
| GET | `/api/sim/receipt` | | Last printed receipt as text, its voucher QR codes (`qr`), receipt count, paper state. |
| GET | `/api/sim/inside` | | For the 3D demo: hopper levels, cashbox, payout fault, last 12 activity lines, log status. |
| POST | `/api/sim/clear-fault` | | The demo's stand in for staff clearing a jam. |
| GET | `/api/qr.svg?code=CL-...` | | A real QR code for a voucher code (other text is refused). |

All `/api/sim/*` endpoints and `/demo` answer 404 when the server runs with `CASHLANE_SIMULATOR=off`.

## Staff

| Method | Path | Body | Does |
| --- | --- | --- | --- |
| POST | `/api/staff/login` | `{"pin": "......"}` | Returns `{"token": "..."}`; 401 wrong PIN, 429 locked. |
| POST | `/api/staff/logout` | | Ends the token in `X-Staff-Token`. |
| GET | `/api/op/check` | | 200 if the token is valid. |
| GET | `/api/op/state` | | The full snapshot, with stock, takings, alerts and activity. |
| POST | `/api/op/refill` | `{"denom": 200, "count": 50}` | Records coins added to a hopper (up to its capacity). |
| POST | `/api/op/float` | | Tops every recycler up to the standard float. |
| POST | `/api/op/empty-cashbox` | | Records the cashbox emptied. |
| POST | `/api/op/clear-fault` | | Clears the payout fault and recovery alerts. |

## Live feeds (WebSocket)

| Path | For | Sends |
| --- | --- | --- |
| `/ws` | Customer screen | The **customer view** on connect and after every change: only `lane`, `session`, `accepted_now`, `message`, `devices`. No stock, takings, alerts or activity. |
| `/ws/staff` | Staff screen | The **full snapshot**, but only after the first message from the browser is `{"token": "..."}` with a valid staff token. A bad or missing token gets `{"error": "unauthorised"}` and the connection closes with code 4401. The token is sent as a message, not in the URL, so it never appears in logs or history. |

Customer answers from the HTTP endpoints are the customer view too.

## The snapshot

| Field | Content |
| --- | --- |
| `lane` | Lane name. |
| `session` | `id`, `state`, `lang`, `items` (code, name, name_fr, price, weight_g, vat_bps, qty), `total`, `vat` (ht, vat, ttc, rates), `cash_in` (pieces), `cash_total`, `card_paid`, `card_method`, `nfc_limit`, `vouchers_in`, `paid`, `remaining`, `change_due`, `change_given` (denom, count), `voucher_out`, `cancelled`, `rounding_gift`, `scale`. |
| `accepted_now` | On the cash screen: every denomination with `ok` true or false. |
| `message` | Last customer message: `id`, `text`, `text_fr`, `level` (info, ok, warn, error). |
| `inventory` | `profile`, `recyclers` (denom, count, capacity, low), `cashbox`, `cashbox_pieces`, `cashbox_capacity`, `recycler_value`, `cashbox_value`. |
| `alerts` | `level`, `kind` (empty, low, full, cashbox_full, fault), `denom`, and for faults `text` and `text_fr`. |
| `events` | The last 40 activity lines, newest first: `ts`, `text`, `text_fr`, `level`. |
| `devices` | `acceptor_enabled`, `dispenser_fault`, `dispenser_fault_fr`, `dispenser_jam_next`, `card_mode`. |
| `today` | `count`, `sales`, `cash`, `card`, `cancelled`. |
| `log` | `ok`, `records`, `why`. |

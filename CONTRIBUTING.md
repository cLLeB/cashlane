# Contributing to CashLane

Thank you for contributing to CashLane!

## Development setup

Python 3.12+ is recommended (matching [the CI workflow](.github/workflows/tests.yml)).

### Windows (PowerShell)

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
```

### macOS or Linux

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

## Running tests

Run the full test suite before opening a pull request:

```powershell
.venv\Scripts\python -m pytest -q
```

(On macOS or Linux, use `.venv/bin/python -m pytest -q`.)

GitHub Actions runs `python -m pytest -q` on both `ubuntu-latest` and `windows-latest` on every push and pull request.

## Running locally

Start the HTTP and WebSocket server:

```powershell
.venv\Scripts\python -m cashlane.server
```

- **3D guided demo:** http://localhost:8400/demo
- **Customer screen:** http://localhost:8400
- **Staff screen:** http://localhost:8400/operator (use the staff PIN printed at server startup)

## Project conventions

- **Simulation results:** Keep the published benchmark files in `results/studies.json`, `results/daysim_hourly_refill.json`, and `results/daysim_no_refill.json` unchanged unless you are intentionally updating published studies. Rerunning `python -m cashlane.studies` writes to `results/my_studies.json` (which is gitignored).
- **Runtime data:** `data/catalog.json` is the only tracked file under `data/`. Runtime state files (`inventory.json`, `vouchers.json`, `transactions.jsonl`, `staff.json`, `session.json`) are gitignored.
- **Documentation parity:** `README.md` and `docs/` have French counterparts in `README.fr.md` and `docs/fr/`. When updating user-facing or developer documentation, keep both languages aligned where appropriate.

## Pull request workflow

1. Create a focused branch from `main` (for example, `docs/contributing-guide` or `feat/card-terminal`).
2. Keep commits clear, concise, and descriptive.
3. Verify all tests pass locally (`pytest -q`).
4. Open a pull request against `main` describing what changed and how it was verified.

# LibraFlow — Multi-Agent Library Simulator v1

**CM 3630 – Multi-Agent Systems** | University library resource allocation and operational coordination

LibraFlow is an executable educational simulation, not a production library management system. It implements autonomous readers, sections, librarians, lending desks, a returns desk and a directory/message agent. An environment controller injects events but does not choose resource allocations. It builds on the milestone 1 prototype (retained in `libraflow/core.py`, `demo.py`, `runtime.py`, `spade_runtime.py` and `tests/test_core.py`). The complete application uses `full.py`, `engine.py`, `full_spade.py`, and the dashboard modules.

## Run immediately (Windows, no dependencies)

Extract the ZIP, open the `LibraFlow` folder in VS Code, and open a terminal in that folder. Python 3.12 is recommended. The local transport also ran under Python 3.13.5 in the development environment.

```powershell
python main.py --transport local
```

Open http://127.0.0.1:8765 in your browser if it does not open automatically. The dashboard starts paused. Click **Load demo requests**, then **Run**. Change the speed or step one simulated hour at a time. Stop the Python process with Ctrl+C. `run_local.bat` is a convenience launcher.

This transport uses one independent asynchronous mailbox per agent. It is fully functional for simulation and testing, but it is **not SPADE/XMPP**. The sidebar explicitly displays the selected runtime.

## Intended assignment stack: SPADE + XMPP

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

`main.py` defaults to SPADE and starts its embedded XMPP server. The same agent decisions run in separate SPADE cyclic behaviors. All messages use SPADE Message objects with thread and performative/protocol metadata. If local XMPP authentication, firewall, or package compatibility causes an error, keep the console output and use the local runtime temporarily. Do not claim the SPADE demo was tested until it runs on your laptop. No real passwords, external API keys or cloud deployment are needed. The embedded server uses synthetic demo credentials only; this application is not intended for internet exposure.

### Optional Pygame visualization (planned senior-inspired stack)

```powershell
.\.venv\Scripts\python.exe main.py --mode pygame --transport spade
```

Or use `--transport local`. Pygame keys: Space run/pause, Right arrow step, D demo requests, R exam rush, F fail staff, N new staff, L late return, E extension, Esc exit. The Pygame view is intentionally simpler; the browser dashboard has the full controls, message filters, inspector and evaluation. Pygame and SPADE could not be installed in the build environment, so these two optional execution paths are **not runtime-tested**. Python compilation passed. The local HTTP API was exercised successfully; browser rendering was blocked by the build environment's browser policy. JavaScript syntax passed Node's syntax check.

## Dashboard

- **Live simulation:** four sections, real resource states, active readers, staff workload, local desk queues and controls. Add an independent reader with preferences. Increase demand, disconnect an agent, add new staff, delay a loan or request an extension. The demo creates a future booking and a competing request for the single copy of AI001.
- **Message space:** real sent messages (most recent 250 available; last 100 matching rows shown). Filter by sender, content, performative or thread. Expand a row to inspect payload. The complete JSONL trace is retained on disk. The `delivered` trace flag means the destination existed when the message was routed; it is not a delivery receipt in SPADE.
- **Agent inspector:** observe each agent's local knowledge, tasks and decision reasons. Inspection is read-only; decisions remain in agents.
- **Evaluation:** live calculated metrics and paired baseline experiments. The baseline uses exact books, fixed duration and fixed first eligible librarian, while MAS permits alternatives, negotiation and rebidding. Both use identical external event schedule and seed; asynchronous scheduling can still vary slightly. Results may favor either system. The comparison is with a deliberately simple baseline, not proof that MAS beats all centralized methods.

## Headless and experiments

```powershell
python main.py --transport local --mode demo --hours 240 --output runs/demo
python main.py --transport local --mode compare --seeds 3 --hours 240 --output runs/compare
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

Comparison uses local transport only. Three seeds means six runs. `comparison.csv` contains the actual results. More seeds and longer horizons are recommended for your report. Never present example or hypothetical figures as measurements.

## Project structure

```
LibraFlow/
  main.py                  CLI / application launcher
  libraflow/
    full.py                six agent classes, utility and protocols, SQLite store
    engine.py              environment, async transport, simulation clock, metrics
    full_spade.py          SPADE/XMPP adapter for full application
    dashboard.py           local HTTP server / command queue
    static/                full HTML/CSS/JS interface
    pygame_view.py         optional Pygame viewer
    core.py, demo.py, runtime.py, spade_runtime.py  milestone 1 reference
  tests/                   milestone 1 and full simulation tests
  docs/                    architecture, demo procedure, verification and limits
  examples/                actual local test/experiment evidence
  run_local.bat             Windows local launcher
  run_spade.bat             Windows SPADE launcher
```

## Storage and limits

`runs/run-001/agents/<agent>.db` stores each agent's last serialized state in a separate SQLite file. `messages.jsonl` records messages; `summary.json` is produced on orderly shutdown/reset. The local dashboard reads live in-memory snapshots rather than writing resources itself. New runs initialize a synthetic collection, and the database snapshots are for inspection/evaluation, not automatic restoration after a crash. Reset starts a new run. Simulated book reservations include retrieval/checkout time, with fixed end dates and one writer per copy. Physical actions are abstract events. On-time checkout and recovery depend on available staff, time and resources; no system can promise full recovery if all eligible resources are offline. No real book database or university borrowing policies are implied.

See `docs/ARCHITECTURE.md`, `docs/DEMO.md` and `docs/VERIFICATION.md` for the module-specific mapping, actual testing and limitations. Course materials and presentation files are kept outside this public repository.

## Borrow-first dashboard (simplified demonstration)

Open **Borrow a book**, choose a title and duration, and select **Check availability**. Choose **Borrow now**, approve a shorter loan, reserve an expected date, search related titles, or cancel. Use **Loan preferences** to set the minimum duration agents may offer. The request waits for your choice, and the section agent checks its copy ledger again before confirming. If availability changes, a new offer requires your approval.

Expected dates use simulated loan due hours and reservation intervals. They mark when the copy is expected to enter checkout processing. The approved loan duration starts at checkout. Select **Continue to checkout** after confirming a future reservation, or **Continue to simulated return** after checkout. Expand **Agent responses** to see the original MAS messages, including librarian bidding and awards. Open **Live simulation**, **Message space**, **Agent inspector**, or **Evaluation** for the academic views.

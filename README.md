# LibraFlow V2 — Multi-Agent Library Simulator

**CM 3630 – Multi-Agent Systems** | University library resource allocation and operational coordination

LibraFlow is an executable educational simulation, not a production library management system. It implements autonomous readers, sections, librarians, lending desks, a returns desk and a directory/message agent. An environment controller injects events but does not choose resource allocations. It builds on the milestone 1 prototype (retained in `libraflow/core.py`, `demo.py`, `runtime.py`, `spade_runtime.py` and `tests/test_core.py`). The complete application uses `full.py`, `engine.py`, `full_spade.py`, and the dashboard modules.

## Run immediately (Windows, no dependencies)

Extract the ZIP, open the `LibraFlow` folder in VS Code, and open a terminal in that folder. Python 3.12 is recommended. The local transport also ran under Python 3.13.5 in the development environment.

```powershell
python main.py --transport local
```

Open http://127.0.0.1:8765 in your browser if it does not open automatically. The dashboard starts paused. Choose **Negotiation** for the AI001 bargaining scenario or **Normal loan** to follow checkout through shelving. Use **Next milestone**, **Step hour**, or **Play** to move through the scenario. Stop the Python process with Ctrl+C. Add `--no-browser` to launch the dashboard without opening a browser.

This transport uses one independent asynchronous mailbox per agent. It is fully functional for simulation and testing, but it is **not SPADE/XMPP**. The sidebar explicitly displays the selected runtime.

## Intended assignment stack: SPADE + XMPP

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py --transport spade
```

`main.py` defaults to SPADE and starts its embedded XMPP server. The same agent decisions run in separate SPADE cyclic behaviors. The adapter sends SPADE messages through the XMPP client with thread, performative, protocol and message ID. SPADE 4.1.4 was verified on the Windows Python 3.13.2 environment. Python 3.12 remains the target setup. The embedded server uses synthetic demo credentials for loopback use.

### Optional Pygame visualization (planned senior-inspired stack)

```powershell
.\.venv\Scripts\python.exe main.py --mode pygame --transport spade
```

Or use `--transport local`. Pygame is a secondary viewer and was outside the V2 runtime checks. The browser dashboard passed Edge checks at 1440×900 and 1280×720.

## Dashboard

- **Live simulation:** seven presets, real message arrows, an agent inspector and loan and Contract-Net timelines. Advanced controls add readers, change demand, disconnect services, add staff, delay returns and request extensions.
- **Message space:** filter by sender, receiver, role, protocol, thread, performative and transport status. Routine heartbeats are hidden by default. Download the full JSONL event trace or the selected conversation CSV.
- **Evaluation:** live checkout, wait, utilization, agreement and recovery metrics. Export live metrics or run a separate three-seed comparison with the fixed-policy baseline.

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

`runs/run-001/agents/<agent>.db` stores each agent's last serialized state for inspection. `messages.jsonl` records messages, decisions and environment events. `summary.json` is produced on orderly shutdown or reset. Reset starts a fresh run and preserves earlier run folders. Reservation intervals include retrieval time and have fixed ends. The dashboard shows the actual checkout hour and remaining time to the due hour separately.

See `docs/ARCHITECTURE.md`, `docs/DEMO.md` and `docs/VERIFICATION.md` for the module-specific mapping, actual testing and limitations. Course materials and presentation files are kept outside this public repository.

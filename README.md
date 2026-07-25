# PLC-Based Conveyor Sorting System

**DecodeLabs Robotics & Automation Internship — Project 4 (Optional Mastery Phase)**

A from-scratch simulation of an industrial PLC control program for an
automated conveyor sorting line, built in Python and validated against real
IEC 61131-3 ladder-logic conventions. Includes a live Pygame HMI dashboard
for visual demonstration.

![CI](https://github.com/<your-username>/plc-conveyor-sorting-system/actions/workflows/ci.yml/badge.svg)

![Dashboard screenshot](docs/assets/dashboard_screenshot.png)

*The live HMI dashboard — RUNNING state, batch counter, transit timer, and E-Stop status all visible in real time.*

---

## What this project demonstrates

Project 4 shifts from computer-vision inspection (Project 2) into
**industrial control & safety** — the discipline of writing logic that is
not just *correct*, but *fails safely* by design. Specifically:

- **Deterministic scan-cycle control** — a `ConveyorPLC.scan_cycle()` engine
  modeled on real PLC input→process→output cycles
- **Rising-edge detection (R_TRIG)** — correctly counting discrete physical
  events (boxes) from sustained sensor signals, instead of over-counting
- **TON timers vs. CTU counters** — correctly separating "elapsed duration"
  logic (pusher transit delay) from "discrete event count" logic (batch size)
- **A strictly mutually-exclusive Finite State Machine** — `IDLE → RUNNING →
  SORTING`, with `FAULT` reachable from any state, preventing output race
  conditions
- **Hardware-independent E-Stop safety** — modeled so that pressing E-Stop
  cuts power *regardless of what the PLC software is doing*, matching
  NFPA 79 / IEC 60204-1 Stop Category 0 requirements
- **Software debounce filtering** for mechanical push-buttons

## Repository structure

```
plc_core/            Pure control logic — zero dependencies, fully unit-tested
  edge_detection.py   R_TRIG rising-edge detector
  timers.py           TON on-delay timer
  counters.py         CTU up-counter
  debounce.py         Mechanical button debounce filter
  safety.py           Hardware safety relay model (E-Stop)
  fsm.py              Idle/Running/Sorting/Fault state machine
  plc.py              Top-level scan_cycle() engine wiring it all together

dashboard/
  hmi.py              Pygame visual HMI — the "digital twin" demo layer

docs/
  ladder_logic.md     Real IEC 61131-3 ladder-diagram documentation,
                       rung-by-rung, mapped directly to the Python code

tests/                34 unit + integration tests covering every module
```

## Running it

```bash
git clone <this-repo>
cd plc-conveyor-sorting-system
pip install -r requirements.txt

# Run the full test suite
python -m pytest tests/ -v

# Launch the visual HMI dashboard
python -m dashboard.hmi
```

### Dashboard controls
| Action | Control |
|---|---|
| Start / Stop conveyor | Click and hold **START** / **STOP** (500ms debounce is visible in real time) |
| Trip the E-Stop | Click **E-STOP** — motor cuts immediately, independent of PLC state |
| Release the E-Stop | Click **RELEASE E-STOP** (simulates the physical twist-reset) |
| Clear the software fault latch | Click **RESET FAULT** (only works after the E-Stop has been released) |
| Spawn a box | Press `B` |
| Spawn a tall box (triggers the reject pusher) | Press `H` |
| Toggle auto box-spawning | Press `A` |

## Design notes & debugging

- **The edge-detection bug is real and testable.** `tests/test_counters.py`
  reproduces the exact failure mode from the spec — a single box blocking a
  sensor for 40 scan cycles — and proves the naive (raw-level) approach
  over-counts while the `RTrig → CTU` pipeline counts exactly once.
- **TON auto-reset semantics** were the trickiest part to get right: a TON
  timer must zero its elapsed time the instant its input drops, rather than
  pausing — this is fundamentally different from how a CTU counter behaves,
  and mixing the two up is flagged explicitly in the project spec's
  "Diagnostic Matrix."
- **A real integration bug surfaced only when running the live dashboard**:
  the batch counter would climb past its preset (e.g. `41 / 5`) instead of
  resetting once a batch completed. Each unit (`CTU`, the FSM) was correct
  in isolation — the bug was in *scan-cycle ordering*: the counter was
  incremented *before* the FSM checked `NOT(b_Batch_Complete)`, so the exact
  box that completed the batch saw `batch_complete = True` on its own pulse
  and was blocked from ever entering `SORTING`, so the system could never
  reach the `SORTING → IDLE` transition that resets the counter. Fixed by
  reading `done` *before* registering the current scan's pulse (matching how
  a real ladder program would evaluate a rung's condition using the coil's
  state at the start of the scan, not mid-update). A regression test
  (`test_batch_counter_resets_after_batch_complete_instead_of_running_away`)
  reproduces this exact failure mode.
- **The E-Stop is deliberately NOT a PLC-gated software check.**
  `HardwareSafetyRelay.motor_power_allowed` changes state the instant
  `.press()` is called, with no PLC scan cycle in between — this mirrors the
  real hardwired safety-relay circuit and is verified in
  `tests/test_plc.py::test_estop_immediately_stops_motor_regardless_of_plc_state`.
- **35/35 tests passing**, covering edge detection, timers, counters, the
  safety relay, FSM transition guards, and full end-to-end PLC scan-cycle
  integration.

## Key skills demonstrated

PLC programming fundamentals · Ladder logic (IEC 61131-3) · Finite state
machine design · Sensor debounce & edge-detection · Industrial safety
standards (NFPA 79 / IEC 60204-1) · Python OOP & dataclasses · Test-driven
development · Pygame visualization

## License

MIT — see [LICENSE](LICENSE).

---

*Batch 2026 — Powered by DecodeLabs*

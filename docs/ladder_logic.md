# Ladder Logic Reference — PLC-Based Conveyor Sorting System

This document is the industrial-control counterpart to the Python
implementation in `plc_core/`. Every rung below corresponds directly to a
function or method in the codebase — read them side by side.

Notation follows standard IEC 61131-3 ladder diagram conventions:

```
--| |--   Normally Open (NO) contact   (TRUE when input is active)
--|/|--   Normally Closed (NC) contact (TRUE when input is NOT active)
--( )--   Coil (output)
--(S)--   Set (latch) coil
--(R)--   Reset (unlatch) coil
[TON]     On-delay timer block
[CTU]     Up-counter block
[R_TRIG]  Rising-edge detector block
```

---

## I/O Map

| Address | Symbol          | Type | Description                          |
|---------|-----------------|------|---------------------------------------|
| %I0.0   | i_Start_PB      | BOOL | Start push button (NO)                |
| %I0.1   | i_Prox_Sensor   | BOOL | Proximity sensor (box present)        |
| %I0.2   | i_EStop_Mon     | BOOL | Safety relay monitoring input         |
| %I0.3   | i_Stop_PB       | BOOL | Stop push button (NC)                 |
| %I0.4   | i_Tall_Sensor   | BOOL | High-level height sensor              |
| %Q1.0   | q_Conv_Motor    | BOOL | Belt drive contactor                  |
| %Q1.1   | q_Reject_Push   | BOOL | Diverter solenoid valve               |
| %Q1.2   | q_Warn_Light    | BOOL | Amber warning beacon                  |

---

## Rung 1 — Hardwired E-Stop (NOT part of PLC ladder logic)

This is deliberately drawn **outside** the PLC program to emphasize that it
is a physical hardware circuit, not software:

```
  L1                                                          L2
  o----[E-STOP 1 NC]----[E-STOP 2 NC]----[E-STOP 3 NC]----(SAFETY RELAY)----o
                                                                 |
                                                     +-----------+-----------+
                                                     |                       |
                                              (MOTOR CONTACTOR K1)   (PLC INPUT %I0.2)
                                              -- direct power cut --   -- monitoring only --
```

**Rule enforced in code:** `plc_core/safety.py::HardwareSafetyRelay`. Note
that `motor_power_allowed` changes state the instant `.press()` is called —
there is no PLC scan cycle in that path at all, exactly like the physical
relay circuit above. The PLC only ever *reads* this state via `i_EStop_Mon`,
the same way `i_EStop_Mon` in this rung diagram only monitors, never gates.

---

## Rung 2 — Idle → Running Transition (T_1→2)

```
  %I0.0        %I0.3        %I0.2       b_EStop_Fault
--| |----------|/|----------| |----------|/|----------( S_Running )--
i_Start_PB   i_Stop_PB    i_EStop_Mon
```

Logic: `T_1→2 = i_Start_PB AND NOT(i_Stop_PB) AND i_EStop_Mon AND NOT(b_EStop_Fault)`

Code: `plc_core/fsm.py::ConveyorFSM.scan()`, `State.IDLE` branch.

---

## Rung 3 — Running → Sorting Transition (T_2→3)

```
  Prox_Pulse    b_EStop_Fault   b_Batch_Complete
--| |------------|/|-------------|/|---------------( S_Sorting )--
[from R_TRIG]
```

Logic: `T_2→3 = i_Prox_Sensor_Pulse AND NOT(b_EStop_Fault) AND NOT(b_Batch_Complete)`

**Critical detail:** the input here is a *rising-edge pulse*, not the raw
sensor level — see Rung 4.

---

## Rung 4 — Box Counting with Edge Detection

```
  i_Prox_Sensor
--| |----[R_TRIG]----+----[CTU]----( batch_count )
                       Q_pulse      PV=5

Naive (WRONG) version — do NOT do this:
  i_Prox_Sensor
--| |------------------[CTU]----( batch_count )     <- over-counts! Counts
                         PV=5                            every scan the box
                                                          blocks the sensor.
```

Code: `plc_core/edge_detection.py::RTrig` feeding `plc_core/counters.py::CTU`,
wired together in `plc_core/plc.py::ConveyorPLC.scan_cycle()` step 4.
`tests/test_counters.py::test_ctu_fed_with_edge_detected_pulses_counts_boxes_correctly`
proves a 40-scan sensor block still yields exactly one count.

---

## Rung 5 — Transit Delay + Pusher Actuation

```
  i_Tall_Sensor
--| |----[R_TRIG]----[TON PT=1.5s]----( q_Reject_Push )
                        (ET, done)
```

Physics behind PT=1.5s: `d / v = 0.75m / 0.5m/s = 1.5s`
(see `plc_core/plc.py::TRANSIT_DELAY_SECONDS`).

**TON vs CTU distinction (Diagnostic Matrix slide):** this rung MUST use a
TON, not a CTU, because we're measuring elapsed *duration* of travel, not
counting discrete events. Using a CTU here would have no notion of time at
all. See `tests/test_timers.py::test_ton_resets_if_input_drops_before_preset`.

---

## Rung 6 — Motor Output (gated by state AND hardware safety)

```
  S_Running     S_Sorting      i_EStop_Mon
--| |------+-----| |-------------| |----------------( q_Conv_Motor )
           |
      (OR branch — motor runs in either Running or Sorting)
```

Code: `plc_core/plc.py::ConveyorPLC.scan_cycle()`, step 7:
`conv_motor = state in (RUNNING, SORTING) and estop_healthy`.

Note this AND with `i_EStop_Mon` is a **belt-and-braces software check** —
the hardware relay has *already* cut real motor power independently
(Rung 1). This rung is what stops the PLC from re-commanding the motor ON
once power is restored, until the FSM has properly cleared the fault.

---

## Rung 7 — Fault Latch and Warning Beacon

```
  NOT(i_EStop_Mon)
--|/|--------------------------------------------------(S) b_EStop_Fault

  b_EStop_Fault
--| |----------------------------------------------------( q_Warn_Light )

  i_EStop_Mon    i_Fault_Reset_PB
--| |--------------|  |---------------------------------(R) b_EStop_Fault
```

Code: `plc_core/plc.py::ConveyorPLC.scan_cycle()`, step 3, and
`plc_core/fsm.py::ConveyorFSM.clear_fault()`. Note the reset coil requires
**both** the relay being healthy again **and** an explicit operator
acknowledgment (`fault_reset_requested`) — matching the "manual reset at the
station" requirement from NFPA 79 / IEC 60204-1.

---

## Finite State Machine Summary

```
              T_1->2                    T_2->3
   [ IDLE ] ---------> [ RUNNING ] ---------> [ SORTING ]
      ^                    |   ^                  |
      |                    |   +------------------+
      |                 i_Stop_PB      (batch incomplete: back to Running)
      |                    |
      |                    v
      +---------------- [ FAULT ] <-------- (from ANY state: b_EStop_Fault)
         clear_fault()
         (explicit only)
```

Mutual exclusivity of these four states is what prevents the "physical
output race conditions" called out on the FSM Topology slide — `q_Conv_Motor`
and `q_Reject_Push` are always derived from exactly one active state per scan.

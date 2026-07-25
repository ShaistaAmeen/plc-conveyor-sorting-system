"""
plc.py
------
The top-level scan-cycle engine. Wires together every module against the
I/O map from "Hardware Architecture & I/O Mapping":

    Inputs                              Outputs
    -------                             -------
    %I0.0 i_Start_PB                    %Q1.0 q_Conv_Motor
    %I0.1 i_Prox_Sensor                 %Q1.1 q_Reject_Push
    %I0.2 i_EStop_Mon                   %Q1.2 q_Warn_Light
    %I0.3 i_Stop_PB
    %I0.4 i_Tall_Sensor

This module deliberately knows nothing about pygame/rendering -- it is a
pure simulation of PLC scan-cycle behavior so it can be unit tested exactly
like a real ladder-logic program would be tested in a simulator such as
Siemens S7-PLCSIM (see "Virtual Commissioning Workflow").
"""

from dataclasses import dataclass

from .counters import CTU
from .debounce import Debounce
from .edge_detection import RTrig
from .fsm import ConveyorFSM, FSMInputs, State
from .safety import HardwareSafetyRelay
from .timers import TON

# Physical constants from "Transit Timing & Pneumatic Delays":
# d = 0.75m, v = 0.5m/s -> t = d / v = 1.5s
TRANSIT_DISTANCE_M = 0.75
BELT_SPEED_MPS = 0.5
TRANSIT_DELAY_SECONDS = TRANSIT_DISTANCE_M / BELT_SPEED_MPS  # 1.5

BATCH_SIZE = 5  # Example batch target for the CTU counter


@dataclass
class PLCInputs:
    """Raw, un-debounced signals as they would arrive from real field wiring."""

    raw_start_pb: bool = False
    raw_stop_pb: bool = False
    raw_prox_sensor: bool = False
    raw_tall_sensor: bool = False
    fault_reset_requested: bool = False  # operator pressed HMI "Reset" after E-stop release


@dataclass
class PLCOutputs:
    """Everything the dashboard/HMI needs to render this scan."""

    q_conv_motor: bool = False
    q_reject_push: bool = False
    q_warn_light: bool = False
    state: State = State.IDLE
    fault_reason: str = ""
    batch_count: int = 0
    batch_size: int = BATCH_SIZE
    transit_timer_elapsed: float = 0.0
    transit_timer_preset: float = TRANSIT_DELAY_SECONDS
    estop_tripped_stations: frozenset = frozenset()


class ConveyorPLC:
    """The complete control program for one scan cycle, called at a fixed rate."""

    def __init__(self, safety_relay: HardwareSafetyRelay | None = None):
        self.safety_relay = safety_relay or HardwareSafetyRelay()

        self._debounce_start = Debounce(stable_seconds_required=0.5)
        self._debounce_stop = Debounce(stable_seconds_required=0.5)

        self._prox_edge = RTrig()
        self._tall_edge = RTrig()

        self._transit_timer = TON(preset_seconds=TRANSIT_DELAY_SECONDS)
        self._batch_counter = CTU(preset_count=BATCH_SIZE)

        self.fsm = ConveyorFSM()

        self._reject_pulse_edge_prev = False  # to emit a clean one-scan pusher pulse
        self._fault_latched = False

    def scan_cycle(self, inputs: PLCInputs, dt_seconds: float) -> PLCOutputs:
        """Execute exactly one PLC scan. dt_seconds is the scan period."""

        # 1. Debounce mechanical push-buttons.
        start_pb = self._debounce_start.scan(inputs.raw_start_pb, dt_seconds)
        stop_pb = self._debounce_stop.scan(inputs.raw_stop_pb, dt_seconds)

        # 2. Edge-detect sensors -- NEVER feed raw sustained levels into
        #    counters/timers directly (see "The Edge Detection Imperative").
        prox_pulse = self._prox_edge.scan(inputs.raw_prox_sensor)
        tall_pulse = self._tall_edge.scan(inputs.raw_tall_sensor)

        # 3. Hardware safety relay is read-only diagnostic info to the PLC.
        #    It already independently cut motor power in hardware if tripped;
        #    the PLC only monitors/latches/reports it here.
        estop_healthy = self.safety_relay.motor_power_allowed
        if not estop_healthy:
            self._fault_latched = True
        elif inputs.fault_reset_requested and self._fault_latched:
            # Software latch can only clear via an explicit operator action,
            # AND only once the hardware relay itself is already healthy.
            self._fault_latched = False
            self.fsm.clear_fault()

        # 4. Batch counter (driven only by clean edge pulses).
        #
        # IMPORTANT ORDERING: we read `done` BEFORE registering this scan's
        # pulse, not after. The FSM's T_2->3 guard (NOT b_Batch_Complete) is
        # meant to block STARTING a new sort once a batch is already done --
        # it must NOT also block the very box whose count completes the
        # batch from entering SORTING in the first place. Using the
        # pre-increment value here is what lets that last box through, while
        # the FSM's own SORTING-state check next scan correctly sees the
        # now-updated (post-increment) `done` value and exits to IDLE.
        batch_complete = self._batch_counter.done
        self._batch_counter.scan(prox_pulse)

        # 5. FSM transition evaluation.
        previous_state = self.fsm.state
        fsm_inputs = FSMInputs(
            i_start_pb=start_pb,
            i_stop_pb=stop_pb,
            i_estop_mon=estop_healthy,
            i_prox_sensor_pulse=prox_pulse,
            b_estop_fault=self._fault_latched,
            b_batch_complete=batch_complete,
        )
        state = self.fsm.scan(fsm_inputs)

        # A completed batch drives SORTING -> IDLE (see fsm.py). That
        # transition is the correct moment to reset the counter (RES) for
        # the next batch -- CTU never auto-resets on its own (by design,
        # matching real IEC 61131-3 CTU semantics), so this must be done
        # explicitly here, exactly like a ladder-logic RES coil tied to
        # that same transition.
        if previous_state == State.SORTING and state == State.IDLE:
            self._batch_counter.reset()

        # 6. Transit timer -- only runs while a tall box is confirmed en
        #    route (modelled here as: timer input stays true from the tall
        #    sensor pulse until the timer completes, then it auto-resets).
        timer_input = tall_pulse or (
            self._transit_timer.elapsed_seconds > 0
            and not self._transit_timer.done
        )
        pusher_ready = self._transit_timer.scan(timer_input, dt_seconds)

        # Emit the pusher solenoid as a single clean pulse the scan the
        # timer completes (not held TRUE indefinitely).
        reject_push = pusher_ready and not self._reject_pulse_edge_prev
        self._reject_pulse_edge_prev = pusher_ready
        if pusher_ready:
            self._transit_timer.reset()

        # 7. Output logic -- strictly gated by state AND hardware safety.
        conv_motor = state in (State.RUNNING, State.SORTING) and estop_healthy
        warn_light = state == State.FAULT

        return PLCOutputs(
            q_conv_motor=conv_motor,
            q_reject_push=reject_push,
            q_warn_light=warn_light,
            state=state,
            fault_reason=self.fsm.fault_reason,
            batch_count=self._batch_counter.accumulated,
            batch_size=BATCH_SIZE,
            transit_timer_elapsed=self._transit_timer.elapsed_seconds,
            transit_timer_preset=TRANSIT_DELAY_SECONDS,
            estop_tripped_stations=self.safety_relay.tripped_stations(),
        )

"""
fsm.py
------
Implements the Finite State Machine described in "Finite State Machine (FSM)
Topology" and "FSM Transition Logic Execution".

States are strictly mutually exclusive to prevent physical output race
conditions (e.g. the motor and pusher never receiving contradictory commands
in the same scan).

    IDLE --(T_1->2)--> RUNNING --(T_2->3)--> SORTING --> (back to RUNNING)
      ^                                                        |
      |                                                        |
      +-------------------- FAULT <---------------------------+
                 (from ANY state, on E-stop trip / timeout)

Transition conditions implemented exactly as specified on the slides:

    T_1->2 = i_Start_PB AND NOT(i_Stop_PB) AND i_EStop_Mon AND NOT(b_EStop_Fault)
    T_2->3 = i_Prox_Sensor AND NOT(b_EStop_Fault) AND NOT(b_Batch_Complete)

Note i_EStop_Mon here is the PLC's monitoring input reading the safety
relay's health (see safety.py) -- it is read-only diagnostic information to
the ladder logic, never the sole mechanism that removes motor power.
"""

from dataclasses import dataclass, field
from enum import Enum, auto


class State(Enum):
    IDLE = auto()
    RUNNING = auto()
    SORTING = auto()
    FAULT = auto()


@dataclass
class FSMInputs:
    """Snapshot of everything the FSM needs to evaluate transitions this scan."""

    i_start_pb: bool = False
    i_stop_pb: bool = False
    i_estop_mon: bool = True          # TRUE = safety relay healthy (no trip)
    i_prox_sensor_pulse: bool = False  # Edge-detected pulse, not raw level
    b_estop_fault: bool = False        # Software-latched fault flag
    b_batch_complete: bool = False


@dataclass
class ConveyorFSM:
    """
    Pure state machine -- no timers, no counters, no I/O of its own.
    plc.py wires this together with the rest of the scan cycle.
    """

    state: State = State.IDLE
    _fault_reason: str = field(default="", repr=False)

    @property
    def fault_reason(self) -> str:
        return self._fault_reason

    def scan(self, inputs: FSMInputs) -> State:
        """Evaluate one scan of transition logic. Returns the resulting state."""

        # A fault can be triggered from ANY state -- highest priority check.
        if inputs.b_estop_fault:
            if self.state != State.FAULT:
                self._fault_reason = "E-Stop tripped / safety relay fault"
            self.state = State.FAULT
            return self.state

        if self.state == State.IDLE:
            t_1_to_2 = (
                inputs.i_start_pb
                and not inputs.i_stop_pb
                and inputs.i_estop_mon
                and not inputs.b_estop_fault
            )
            if t_1_to_2:
                self.state = State.RUNNING

        elif self.state == State.RUNNING:
            if inputs.i_stop_pb:
                self.state = State.IDLE
                return self.state

            t_2_to_3 = (
                inputs.i_prox_sensor_pulse
                and not inputs.b_estop_fault
                and not inputs.b_batch_complete
            )
            if t_2_to_3:
                self.state = State.SORTING

        elif self.state == State.SORTING:
            # Sorting is transient: once this scan's sort action has been
            # dispatched (handled by plc.py's timer-driven pusher logic),
            # control returns to RUNNING to continue watching for the next box.
            if inputs.b_batch_complete:
                self.state = State.IDLE
            else:
                self.state = State.RUNNING

        elif self.state == State.FAULT:
            # Fault can only be cleared by an explicit manual reset, handled
            # by plc.py calling clear_fault() once the operator has reset the
            # physical E-stop AND acknowledged on the HMI. The FSM will not
            # leave FAULT on its own just because b_estop_fault reads False
            # for one scan -- that is enforced by the software latch upstream.
            pass

        return self.state

    def clear_fault(self) -> None:
        """Called only after an explicit operator-acknowledged manual reset."""
        if self.state == State.FAULT:
            self.state = State.IDLE
            self._fault_reason = ""

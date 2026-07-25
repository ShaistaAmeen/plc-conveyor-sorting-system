from plc_core.fsm import ConveyorFSM, FSMInputs, State


def test_starts_in_idle():
    fsm = ConveyorFSM()
    assert fsm.state == State.IDLE


def test_idle_to_running_requires_all_conditions():
    fsm = ConveyorFSM()
    # Missing start_pb -> stays idle
    fsm.scan(FSMInputs(i_start_pb=False, i_stop_pb=False, i_estop_mon=True))
    assert fsm.state == State.IDLE

    # All conditions met -> transitions
    fsm.scan(FSMInputs(i_start_pb=True, i_stop_pb=False, i_estop_mon=True))
    assert fsm.state == State.RUNNING


def test_idle_to_running_blocked_if_stop_pb_held():
    fsm = ConveyorFSM()
    fsm.scan(FSMInputs(i_start_pb=True, i_stop_pb=True, i_estop_mon=True))
    assert fsm.state == State.IDLE


def test_idle_to_running_blocked_if_estop_not_healthy():
    fsm = ConveyorFSM()
    fsm.scan(FSMInputs(i_start_pb=True, i_stop_pb=False, i_estop_mon=False))
    assert fsm.state == State.IDLE


def test_running_to_sorting_on_prox_pulse():
    fsm = ConveyorFSM()
    fsm.scan(FSMInputs(i_start_pb=True, i_stop_pb=False, i_estop_mon=True))
    assert fsm.state == State.RUNNING

    fsm.scan(FSMInputs(i_estop_mon=True, i_prox_sensor_pulse=True))
    assert fsm.state == State.SORTING


def test_cannot_jump_directly_from_idle_to_sorting():
    """Core FSM guarantee from the slides: sorting must always pass through
    the monitored Running state first."""
    fsm = ConveyorFSM()
    fsm.scan(FSMInputs(i_estop_mon=True, i_prox_sensor_pulse=True))  # no start_pb
    assert fsm.state == State.IDLE


def test_stop_pb_returns_running_to_idle():
    fsm = ConveyorFSM()
    fsm.scan(FSMInputs(i_start_pb=True, i_estop_mon=True))
    assert fsm.state == State.RUNNING
    fsm.scan(FSMInputs(i_stop_pb=True, i_estop_mon=True))
    assert fsm.state == State.IDLE


def test_estop_fault_forces_fault_state_from_any_state():
    fsm = ConveyorFSM()
    fsm.scan(FSMInputs(i_start_pb=True, i_estop_mon=True))
    assert fsm.state == State.RUNNING

    fsm.scan(FSMInputs(i_estop_mon=False, b_estop_fault=True))
    assert fsm.state == State.FAULT
    assert fsm.fault_reason != ""


def test_fault_state_persists_until_explicit_clear():
    fsm = ConveyorFSM()
    fsm.scan(FSMInputs(b_estop_fault=True))
    assert fsm.state == State.FAULT

    # Even if the fault flag reads False for a scan, FSM should NOT
    # auto-recover -- clearing must be explicit via clear_fault().
    fsm.scan(FSMInputs(b_estop_fault=False))
    assert fsm.state == State.FAULT

    fsm.clear_fault()
    assert fsm.state == State.IDLE


def test_sorting_returns_to_running_when_batch_incomplete():
    fsm = ConveyorFSM()
    fsm.scan(FSMInputs(i_start_pb=True, i_estop_mon=True))
    fsm.scan(FSMInputs(i_estop_mon=True, i_prox_sensor_pulse=True))
    assert fsm.state == State.SORTING

    fsm.scan(FSMInputs(i_estop_mon=True, b_batch_complete=False))
    assert fsm.state == State.RUNNING


def test_sorting_returns_to_idle_when_batch_complete():
    fsm = ConveyorFSM()
    fsm.scan(FSMInputs(i_start_pb=True, i_estop_mon=True))
    fsm.scan(FSMInputs(i_estop_mon=True, i_prox_sensor_pulse=True))
    assert fsm.state == State.SORTING

    fsm.scan(FSMInputs(i_estop_mon=True, b_batch_complete=True))
    assert fsm.state == State.IDLE

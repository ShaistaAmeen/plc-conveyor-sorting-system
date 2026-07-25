from plc_core.fsm import State
from plc_core.plc import ConveyorPLC, PLCInputs, TRANSIT_DELAY_SECONDS
from plc_core.safety import HardwareSafetyRelay


def run_scans(plc, inputs, dt_seconds, n):
    out = None
    for _ in range(n):
        out = plc.scan_cycle(inputs, dt_seconds)
    return out


def test_motor_off_in_idle():
    plc = ConveyorPLC()
    out = plc.scan_cycle(PLCInputs(), dt_seconds=0.01)
    assert out.q_conv_motor is False
    assert out.state == State.IDLE


def test_debounced_start_button_brings_motor_on():
    plc = ConveyorPLC()
    # Hold start for >500ms (debounce window) at 10ms scans -> 60 scans
    inputs = PLCInputs(raw_start_pb=True)
    out = run_scans(plc, inputs, dt_seconds=0.01, n=60)
    assert out.state == State.RUNNING
    assert out.q_conv_motor is True


def test_estop_immediately_stops_motor_regardless_of_plc_state():
    relay = HardwareSafetyRelay()
    plc = ConveyorPLC(safety_relay=relay)
    run_scans(plc, PLCInputs(raw_start_pb=True), dt_seconds=0.01, n=60)
    assert plc.fsm.state == State.RUNNING

    relay.press("estop_1")  # hardware trip, independent of PLC scan
    out = plc.scan_cycle(PLCInputs(), dt_seconds=0.01)

    assert out.q_conv_motor is False
    assert out.state == State.FAULT
    assert out.q_warn_light is True


def test_fault_requires_relay_clear_and_operator_ack_to_recover():
    relay = HardwareSafetyRelay()
    plc = ConveyorPLC(safety_relay=relay)
    relay.press("estop_1")
    plc.scan_cycle(PLCInputs(), dt_seconds=0.01)
    assert plc.fsm.state == State.FAULT

    # Operator requests reset but relay is still tripped -> must stay FAULT
    out = plc.scan_cycle(PLCInputs(fault_reset_requested=True), dt_seconds=0.01)
    assert out.state == State.FAULT

    # Relay physically reset at the station, THEN operator acknowledges
    relay.manual_reset("estop_1")
    out = plc.scan_cycle(PLCInputs(fault_reset_requested=True), dt_seconds=0.01)
    assert out.state == State.IDLE


def test_pusher_fires_after_transit_delay_from_tall_box_detection():
    plc = ConveyorPLC()
    # Get to RUNNING first
    run_scans(plc, PLCInputs(raw_start_pb=True), dt_seconds=0.01, n=60)

    # Tall box sensor pulses once
    plc.scan_cycle(PLCInputs(raw_tall_sensor=True), dt_seconds=0.01)
    out = plc.scan_cycle(PLCInputs(raw_tall_sensor=False), dt_seconds=0.01)
    assert out.q_reject_push is False  # not enough time elapsed yet

    # Advance time close to the 1.5s transit delay
    steps = int(TRANSIT_DELAY_SECONDS / 0.1) - 1
    out = run_scans(plc, PLCInputs(raw_tall_sensor=False), dt_seconds=0.1, n=steps)
    assert out.q_reject_push is False

    out = plc.scan_cycle(PLCInputs(raw_tall_sensor=False), dt_seconds=0.1)
    assert out.q_reject_push is True


def test_batch_counter_resets_after_batch_complete_instead_of_running_away():
    """Reproduces the exact bug observed in the live dashboard: batch count
    climbing past its preset (e.g. 41/5) instead of resetting to 0 once a
    batch completes, because CTU never auto-resets on its own."""
    plc = ConveyorPLC()
    run_scans(plc, PLCInputs(raw_start_pb=True), dt_seconds=0.01, n=60)

    def pulse_one_box():
        out = None
        for _ in range(40):
            out = plc.scan_cycle(
                PLCInputs(raw_start_pb=True, raw_prox_sensor=True), dt_seconds=0.01
            )
        # sensor clears between boxes so the next box produces a fresh edge
        out = plc.scan_cycle(
            PLCInputs(raw_start_pb=True, raw_prox_sensor=False), dt_seconds=0.01
        )
        return out

    out = None
    for _ in range(5):
        out = pulse_one_box()

    # Batch of 5 complete -> counter must have reset back to 0, not sat at 5+
    assert out.batch_count == 0

    # And the system must be able to start counting a fresh batch afterwards
    out = pulse_one_box()
    assert out.batch_count == 1


def test_batch_counter_increments_once_per_box_via_prox_sensor():
    plc = ConveyorPLC()
    run_scans(plc, PLCInputs(raw_start_pb=True), dt_seconds=0.01, n=60)

    # Simulate one box blocking the prox sensor for 40 scans (~400ms)
    for _ in range(40):
        out = plc.scan_cycle(
            PLCInputs(raw_start_pb=True, raw_prox_sensor=True), dt_seconds=0.01
        )
    assert out.batch_count == 1  # exactly one count despite 40 scans of TRUE

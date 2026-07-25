from plc_core.safety import HardwareSafetyRelay


def test_motor_power_allowed_by_default():
    relay = HardwareSafetyRelay()
    assert relay.motor_power_allowed is True


def test_pressing_estop_immediately_blocks_power():
    relay = HardwareSafetyRelay()
    relay.press("estop_1")
    assert relay.motor_power_allowed is False


def test_power_stays_blocked_until_manual_reset():
    relay = HardwareSafetyRelay()
    relay.press("estop_1")
    assert relay.motor_power_allowed is False
    # Simply "checking" the state again must not clear it -- only an
    # explicit manual_reset() call may.
    assert relay.motor_power_allowed is False
    relay.manual_reset("estop_1")
    assert relay.motor_power_allowed is True


def test_multiple_estops_all_must_be_cleared():
    """If two stations are tripped, resetting only one must NOT restore power --
    this models real multi-zone conveyor lines with several E-stop buttons."""
    relay = HardwareSafetyRelay()
    relay.press("estop_1")
    relay.press("estop_2")
    relay.manual_reset("estop_1")
    assert relay.motor_power_allowed is False  # estop_2 still tripped
    relay.manual_reset("estop_2")
    assert relay.motor_power_allowed is True


def test_tripped_stations_reported_for_hmi_diagnostics():
    relay = HardwareSafetyRelay()
    relay.press("estop_2")
    assert relay.tripped_stations() == frozenset({"estop_2"})

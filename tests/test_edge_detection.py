from plc_core.edge_detection import RTrig


def test_single_pulse_on_rising_edge():
    trig = RTrig()
    assert trig.scan(False) is False
    assert trig.scan(True) is True   # rising edge -> one pulse
    assert trig.scan(True) is False  # still held true -> no repeat pulse
    assert trig.scan(True) is False


def test_sustained_high_produces_exactly_one_pulse():
    """Reproduces the '40 false counts from one box' bug scenario and
    confirms RTrig collapses it to exactly one pulse."""
    trig = RTrig()
    pulses = [trig.scan(True) for _ in range(40)]  # sensor blocked for 40 scans
    assert sum(pulses) == 1
    assert pulses[0] is True
    assert all(p is False for p in pulses[1:])


def test_pulse_fires_again_after_falling_and_rising():
    trig = RTrig()
    assert trig.scan(True) is True
    assert trig.scan(False) is False
    assert trig.scan(True) is True  # new rising edge -> new pulse


def test_reset_clears_previous_state():
    trig = RTrig()
    trig.scan(True)
    trig.reset()
    # After reset, previous is cleared, so True again should read as a fresh
    # rising edge -- confirms reset() actually resets internal memory.
    assert trig.scan(True) is True

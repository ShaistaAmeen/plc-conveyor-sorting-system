from plc_core.timers import TON


def test_ton_not_done_before_preset():
    ton = TON(preset_seconds=1.5)
    assert ton.scan(True, dt_seconds=0.5) is False
    assert ton.scan(True, dt_seconds=0.5) is False
    assert ton.elapsed_seconds == 1.0


def test_ton_done_exactly_at_preset():
    ton = TON(preset_seconds=1.5)
    ton.scan(True, dt_seconds=0.5)
    ton.scan(True, dt_seconds=0.5)
    assert ton.scan(True, dt_seconds=0.5) is True
    assert ton.done is True


def test_ton_resets_if_input_drops_before_preset():
    """This is the core TON-vs-CTU distinction: dropping the input mid-way
    must zero the elapsed time, not pause it."""
    ton = TON(preset_seconds=1.5)
    ton.scan(True, dt_seconds=1.0)
    assert ton.elapsed_seconds == 1.0
    ton.scan(False, dt_seconds=0.5)  # input drops -> auto reset
    assert ton.elapsed_seconds == 0.0
    assert ton.done is False


def test_transit_delay_matches_physics_calculation():
    """d = 0.75m, v = 0.5m/s -> t = 1.5s, per the slide's worked example."""
    distance_m = 0.75
    speed_mps = 0.5
    expected_seconds = distance_m / speed_mps
    assert expected_seconds == 1.5

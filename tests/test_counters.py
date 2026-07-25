from plc_core.counters import CTU
from plc_core.edge_detection import RTrig


def test_ctu_counts_only_on_pulse():
    ctu = CTU(preset_count=3)
    assert ctu.scan(True) is False   # 1
    assert ctu.scan(True) is False   # 2 (if fed raw levels this would already over-count)
    assert ctu.accumulated == 2


def test_ctu_done_at_preset():
    ctu = CTU(preset_count=2)
    ctu.scan(True)
    assert ctu.scan(True) is True
    assert ctu.done is True


def test_ctu_does_not_auto_reset():
    """Unlike TON, CTU must retain its count until an explicit reset()."""
    ctu = CTU(preset_count=2)
    ctu.scan(True)
    ctu.scan(False)
    ctu.scan(False)
    assert ctu.accumulated == 1  # unchanged by the False scans
    ctu.reset()
    assert ctu.accumulated == 0


def test_ctu_fed_with_edge_detected_pulses_counts_boxes_correctly():
    """Integration-style check: RTrig + CTU together should count exactly
    one box per sustained sensor block, matching the real sensor behavior
    described in 'The Edge Detection Imperative'."""
    trig = RTrig()
    ctu = CTU(preset_count=2)

    # Box 1 blocks sensor for 40 scans (400ms at 10ms/scan)
    for _ in range(40):
        ctu.scan(trig.scan(True))
    # Sensor clears
    ctu.scan(trig.scan(False))

    assert ctu.accumulated == 1

    # Box 2 blocks sensor for 40 scans
    for _ in range(40):
        ctu.scan(trig.scan(True))

    assert ctu.accumulated == 2
    assert ctu.done is True

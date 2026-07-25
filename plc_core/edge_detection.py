"""
edge_detection.py
------------------
Implements R_TRIG (Rising Edge Trigger) — the standard IEC 61131-3 function
block used to convert a sustained digital signal into a single one-scan pulse.

Why this exists (see docs/ladder_logic.md > "The Edge Detection Imperative"):
A proximity sensor stays TRUE for the entire time a box blocks it (e.g. 400ms).
A PLC scans every ~10ms. A naive "if sensor_is_true: count += 1" check would
increment the counter on EVERY scan the box is present -> ~40 false counts
for a single physical box.

R_TRIG solves this by only firing TRUE on the exact scan where the input
transitions from FALSE -> TRUE, and staying FALSE on every subsequent scan
until the input goes back to FALSE and rises again.
"""

from dataclasses import dataclass


@dataclass
class RTrig:
    """Rising-edge (positive-edge) trigger, one instance per monitored signal."""

    _previous: bool = False

    def scan(self, current_value: bool) -> bool:
        """
        Call this once per PLC scan cycle with the current raw input state.

        Returns True for exactly one scan when current_value transitions
        from False -> True. Returns False on every other scan.
        """
        pulse = current_value and not self._previous
        self._previous = current_value
        return pulse

    def reset(self) -> None:
        """Clear the stored previous state (e.g. on system reset / fault clear)."""
        self._previous = False

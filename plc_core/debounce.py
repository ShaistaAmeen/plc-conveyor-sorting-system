"""
debounce.py
-----------
Implements the software debounce filter called out in the "Diagnostic Note"
on the Hardware Architecture & I/O Mapping slide:

    "Software-based debounce filters (e.g., 500ms) are applied to mechanical
    inputs to prevent false state transitions from contact bounce."

Mechanical push-buttons (i_Start_PB, i_Stop_PB) physically "bounce" for a
few milliseconds when pressed/released, producing rapid noisy transitions
that could otherwise be misread as multiple button presses. This filter
only accepts a new state once the raw input has held steady for the
configured debounce window.
"""

from dataclasses import dataclass


@dataclass
class Debounce:
    """Debounces a raw boolean input signal."""

    stable_seconds_required: float = 0.5  # 500ms per the slide
    _candidate_value: bool = False
    _accepted_value: bool = False
    _candidate_elapsed: float = 0.0

    def scan(self, raw_value: bool, dt_seconds: float) -> bool:
        """Call once per scan with the raw (bouncy) input. Returns the
        debounced, stable value."""
        if raw_value != self._candidate_value:
            # Input changed -- restart the stability timer for this new value.
            self._candidate_value = raw_value
            self._candidate_elapsed = 0.0
        else:
            self._candidate_elapsed += dt_seconds

        if self._candidate_elapsed >= self.stable_seconds_required:
            self._accepted_value = self._candidate_value

        return self._accepted_value

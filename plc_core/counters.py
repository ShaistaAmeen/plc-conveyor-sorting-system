"""
counters.py
-----------
Implements CTU (Up Counter) — IEC 61131-3 standard counter block.

Use case in this project: counting exactly N boxes to complete a sort batch.

Key behavioral rule (per the Diagnostic Matrix slide):
- CTU requires a *transition-based rising-edge pulse* as its count input,
  NOT a sustained level. In this project that pulse always comes from an
  RTrig instance (see edge_detection.py) wrapping the raw sensor signal.
- Unlike TON, CTU does NOT auto-reset when its input drops. The accumulated
  value (CV) is retained until an explicit reset() call is issued.
"""

from dataclasses import dataclass


@dataclass
class CTU:
    """Up counter. preset_count is the target number of counted events (PV)."""

    preset_count: int
    accumulated: int = 0

    @property
    def done(self) -> bool:
        """Q output: TRUE once accumulated >= preset_count."""
        return self.accumulated >= self.preset_count

    def scan(self, count_pulse: bool) -> bool:
        """
        Call once per scan cycle.

        count_pulse: MUST be a one-scan rising-edge pulse (e.g. from
                     RTrig.scan(...)), not a raw sustained sensor level.
                     Passing a raw level here will over-count, exactly the
                     bug described in "The Edge Detection Imperative".

        Returns the current `done` (Q) state after this scan.
        """
        if count_pulse:
            self.accumulated += 1
        return self.done

    def reset(self) -> None:
        """Explicit reset (RES) — CTU does not clear itself automatically."""
        self.accumulated = 0

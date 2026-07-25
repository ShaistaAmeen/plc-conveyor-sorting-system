"""
timers.py
---------
Implements TON (On-Delay Timer) — IEC 61131-3 standard timer block.

Use case in this project: delaying pusher actuation so it fires exactly when
a detected box has physically traveled from the sensor to the pusher
position (see docs/ladder_logic.md > "Transit Timing & Pneumatic Delays").

Key behavioral rule (per the Diagnostic Matrix slide):
- TON requires a *maintained* continuous TRUE input to accumulate elapsed time.
- If the input drops to FALSE before reaching the preset time, the elapsed
  time automatically resets to 0. It does NOT hold its progress.
- This is fundamentally different from a counter (see counters.py), which
  accumulates discrete events and only resets on an explicit command.
"""

from dataclasses import dataclass


@dataclass
class TON:
    """On-delay timer. preset_seconds is the time (PT) the input must be
    continuously TRUE before the output (Q) becomes TRUE."""

    preset_seconds: float
    elapsed_seconds: float = 0.0
    _running: bool = False

    @property
    def done(self) -> bool:
        """Q output: TRUE once elapsed_seconds >= preset_seconds."""
        return self.elapsed_seconds >= self.preset_seconds

    def scan(self, input_state: bool, dt_seconds: float) -> bool:
        """
        Call once per scan cycle.

        input_state: the condition that must stay TRUE for timing to proceed
                     (e.g. "box detected and en route to pusher").
        dt_seconds:  elapsed real time since the last scan (the scan period).

        Returns the current `done` (Q) state after this scan.
        """
        if input_state:
            self.elapsed_seconds += dt_seconds
        else:
            # TON auto-resets the instant the input goes FALSE.
            self.elapsed_seconds = 0.0
            self._running = False
        return self.done

    def reset(self) -> None:
        self.elapsed_seconds = 0.0
        self._running = False

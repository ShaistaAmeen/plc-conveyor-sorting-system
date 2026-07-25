"""
safety.py
---------
Models the hardware safety relay described in "Strict E-Stop Safety Mandates"
and "E-Stop Identification & PLC Coordination".

CRITICAL DESIGN PRINCIPLE — this is the whole point of the module:
The E-stop's power-cutoff path is modeled as *physically independent* of the
PLC's scan cycle. In real hardware this is achieved with a dual-contact
E-stop button:
    Contact 1 (NC): wired directly in series to the safety relay -> motor
                    power. This is a hardwired circuit; the PLC is not in
                    this path at all.
    Contact 2:      wired to a discrete PLC input purely for MONITORING
                    (diagnostics, HMI display, and software latching).

If we modeled the E-stop only as a PLC input that the ladder logic checks
and then decides whether to de-energize the motor, we would be reproducing
exactly the "Prohibited (Software-Dependent)" pattern the slides warn against:
a PLC firmware lockup would mean the motor never gets de-energized.

So: HardwareSafetyRelay.motor_power_allowed is TRUE/FALSE completely on its
own, driven only by the physical E-stop buttons. The PLC (see fsm.py) reads
this value the same way it reads i_EStop_Mon in real hardware -- as a
monitoring/diagnostic input -- and never uses it as the sole mechanism
stopping the motor.
"""

from dataclasses import dataclass, field


@dataclass
class HardwareSafetyRelay:
    """
    Simulates the physical safety relay circuit that E-stop buttons are
    wired into. This object's state changes are NOT gated by the PLC scan
    cycle -- pressing an E-stop takes effect immediately, exactly like a
    real hardwired relay would, regardless of what the PLC is doing.
    """

    # Tracks which E-stop stations (by id) are currently pressed/latched.
    _tripped_stations: set = field(default_factory=set)

    @property
    def motor_power_allowed(self) -> bool:
        """
        Hardware truth: TRUE only if no E-stop station is tripped.
        This is Stop Category 0 behavior (IEC 60204-1): immediate,
        uncontrolled removal of power the instant any E-stop is pressed.
        """
        return len(self._tripped_stations) == 0

    def press(self, station_id: str) -> None:
        """Simulate a physical E-stop button being pressed. Latches immediately."""
        self._tripped_stations.add(station_id)

    def manual_reset(self, station_id: str) -> bool:
        """
        Simulate the physical twist/pull-to-release + reset button action.
        Per NFPA 79 / IEC 60204-1, an E-stop must be manually reset at the
        station before that station stops blocking motor power -- it cannot
        be reset remotely by PLC/software command alone.

        Returns True if this station's trip was cleared. Note the relay may
        still block power if OTHER stations remain tripped.
        """
        if station_id in self._tripped_stations:
            self._tripped_stations.discard(station_id)
            return True
        return False

    def tripped_stations(self) -> frozenset:
        """Read-only view of currently tripped station ids (for HMI diagnostics)."""
        return frozenset(self._tripped_stations)

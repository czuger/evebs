"""Test doubles for the daemon: a controllable clock and recording units."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from evebs.daemon.clock import Clock
from evebs.daemon.planner import Unit
from evebs.daemon.units import Outcome, UnitContext, UnitFn

START = datetime(2026, 11, 29, 12, 0, tzinfo=UTC)


class FakeClock(Clock):
    """Clock that only moves when told to."""

    def __init__(self, now: datetime = START) -> None:
        self.current = now
        self.mono = 0.0

    def now(self) -> datetime:
        return self.current

    def monotonic(self) -> float:
        return self.mono

    def advance(self, seconds: float) -> None:
        self.current += timedelta(seconds=seconds)
        self.mono += seconds


class Recorder:
    """Unit table whose functions record the units they receive."""

    def __init__(self) -> None:
        self.calls: list[Unit] = []

    def ok(self, message: str = 'ok', finished: bool = True, marks: tuple[str, ...] = ()) -> UnitFn:
        def run(ctx: UnitContext, unit: Unit) -> Outcome:
            self.calls.append(unit)
            return Outcome(True, message, finished=finished, marks=marks)
        return run

    def raises(self, error: Exception) -> UnitFn:
        def run(ctx: UnitContext, unit: Unit) -> Outcome:
            self.calls.append(unit)
            raise error
        return run

    def call(self, fn: Callable[[UnitContext, Unit], Outcome]) -> UnitFn:
        def run(ctx: UnitContext, unit: Unit) -> Outcome:
            self.calls.append(unit)
            return fn(ctx, unit)
        return run

    @property
    def kinds(self) -> list[str]:
        return [unit.kind for unit in self.calls]

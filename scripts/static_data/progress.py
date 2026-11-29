"""Report progress for long-running static data imports."""


import sys
import time
from collections.abc import Callable

COMMIT_EVERY = 2000


PROGRESS_EVERY = 5000


_step_timings: list[tuple[str, float]] = []


def _fmt(n: int) -> str:
    """Group thousands in script progress counts.

    Args:
        n: Number of source records or database rows.
    """
    return f'{n:,}'


def _step(label: str) -> Callable[[str], None]:
    """Context manager-like helper — call with a label, returns a closer.

    Args:
        label: Name shown in the progress log.
    """
    print(f'\n>>> {label}')
    sys.stdout.flush()
    t0 = time.perf_counter()

    def done(summary: str='') -> None:
        """Record the elapsed time and report the completed phase.

        Args:
            summary: Optional outcome counts for the completed phase.
        """
        elapsed = time.perf_counter() - t0
        msg = f'    done in {elapsed:.1f}s'
        if summary:
            msg += f'  —  {summary}'
        print(msg)
        sys.stdout.flush()
        _step_timings.append((label, elapsed))

    return done


def _progress(i: int, label: str='records') -> None:
    """Report the number of processed records and flush the log.

    Args:
        i: Number of records processed in the current phase.
        label: Unit name shown after the record count.
    """
    print(f'    … {_fmt(i)} {label}')
    sys.stdout.flush()


def _print_summary(wall: float) -> None:
    """Print each import phase's elapsed time and total duration.

    Args:
        wall: Total import time in seconds.
    """
    if not _step_timings:
        return
    print('\n' + '=' * 60)
    print('  SUMMARY')
    print('=' * 60)
    for label, elapsed in _step_timings:
        bar = '█' * max(1, int(elapsed / max(t for _, t in _step_timings) * 30))
        print(f'  {elapsed:6.1f}s  {bar}  {label}')
    print('-' * 60)
    print(f'  total wall time: {wall:.1f}s')
    print('=' * 60)

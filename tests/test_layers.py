"""Import rules between the three layers: core ← web, core ← daemon.

``core`` is shared by both processes and must not depend on either; the web
app must never load Prophet (it would bloat gunicorn); the daemon is not a
Flask app beyond ``create_db_app``; nothing spawns subprocesses.
"""

import ast
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / 'evebs'

HEAVY = {'prophet', 'pandas'}
HEAVY_ALLOWED = {
    'evebs/core/market/market_forecast.py',
    'evebs/core/market/update_prophet_forecasts.py',
    'evebs/core/market/compute_prophet_params.py',
}
FLASK_IN_CORE = {
    'evebs/core/db.py': {'flask', 'flask_sqlalchemy'},
    'evebs/core/models/tables/user.py': {'flask_login'},   # UserMixin
}


def _modules(path: Path) -> set[str]:
    """Top-level names a file imports, plus full ``evebs.*`` module paths."""
    found = set()
    for node in ast.walk(ast.parse(path.read_text(), filename=str(path))):
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names = [node.module]
        else:
            continue
        for name in names:
            found.add(name.split('.')[0])
            if name.startswith('evebs.'):
                found.add(name)
    return found


def _files(layer: str) -> list[Path]:
    return sorted((PACKAGE / layer).rglob('*.py'))


def _rel(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def _violations(layer: str, forbidden: callable) -> list[str]:
    bad = []
    for path in _files(layer):
        for module in sorted(_modules(path)):
            if forbidden(_rel(path), module):
                bad.append(f'{_rel(path)} imports {module}')
    return bad


def _is_layer(module: str, *layers: str) -> bool:
    return any(module == f'evebs.{layer}' or module.startswith(f'evebs.{layer}.') for layer in layers)


def test_core_depends_on_neither_web_nor_daemon() -> None:
    assert _violations('core', lambda path, m: _is_layer(m, 'web', 'daemon')) == []


def test_core_uses_flask_only_for_the_database() -> None:
    def forbidden(path: str, module: str) -> bool:
        if module not in {'flask', 'flask_login', 'flask_sqlalchemy'}:
            return False
        if module == 'flask_sqlalchemy':
            return False   # the ORM base used by every model
        return module not in FLASK_IN_CORE.get(path, set())

    assert _violations('core', forbidden) == []


def test_web_does_not_import_the_daemon_or_prophet() -> None:
    assert _violations('web', lambda path, m: _is_layer(m, 'daemon') or m in HEAVY) == []


def test_daemon_does_not_import_the_web_or_flask() -> None:
    assert _violations('daemon', lambda path, m: _is_layer(m, 'web') or m in {'flask', 'flask_login'}) == []


@pytest.mark.parametrize('layer', ['core', 'web', 'daemon'])
def test_prophet_and_pandas_stay_in_the_forecast_modules(layer: str) -> None:
    assert _violations(layer, lambda path, m: m in HEAVY and path not in HEAVY_ALLOWED) == []


@pytest.mark.parametrize('layer', ['core', 'web', 'daemon'])
def test_nothing_spawns_subprocesses(layer: str) -> None:
    assert _violations(layer, lambda path, m: m == 'subprocess') == []


def test_web_app_does_not_load_prophet_at_runtime() -> None:
    """Building the web app, transitively, never imports Prophet or pandas."""
    code = (
        'import sys\n'
        'from evebs.web.app import create_app\n'
        'create_app()\n'
        f'print(sorted(m for m in {sorted(HEAVY)!r} if m in sys.modules))\n'
    )
    result = subprocess.run([sys.executable, '-c', code], cwd=ROOT, capture_output=True, text=True, check=True)
    assert result.stdout.strip().splitlines()[-1] == '[]'

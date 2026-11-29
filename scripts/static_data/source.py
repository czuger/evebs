"""Read localized records from the EVE static data export."""

import json
import os
from collections.abc import Iterator

from evebs.core.esi.esi_client import JSONValue

DATA_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    'data', 'eve_static_data'
)




def read_records(filename: str) -> Iterator[dict[str, JSONValue]]:
    """Stream source records from an SDE JSON-lines file.

    Args:
        filename: JSON-lines file relative to the SDE directory.
    """
    path = os.path.join(DATA_DIR, filename)
    with open(path, encoding='utf-8') as fh:
        for line in fh:
            line = line.strip()
            if line:
                yield json.loads(line)


def _en(obj: dict[str, JSONValue], field: str='name') -> str:
    """Read the canonical English catalog text.

    Args:
        obj: One source record from the static data export.
        field: Name of the field containing the source text.
    """
    val = obj.get(field)
    if isinstance(val, dict):
        return val.get('en') or next(iter(val.values()), '') or ''
    return val or ''


def _french_value(record: dict[str, object], field: str) -> str | None:
    """Read a French catalog field without substituting a different locale.

    Args:
        record: Source record from the static data export.
        field: Localized field, such as name or description.

    Returns:
        French text when the export includes it.
    """
    value = record.get(field)
    if not isinstance(value, dict):
        return None
    text = value.get('fr')
    return text if isinstance(text, str) and text else None

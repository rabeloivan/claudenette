"""The group's world files: the item and NPC identifiers they declare, and the
names a player may type for one of them."""
import json
from pathlib import Path
import re
from typing import Any

from . import build


def _data_files(directory: Path) -> Any:
    """(path, text) of the JSON and YAML files outside build and hidden
    folders."""
    for path in sorted(Path(directory).rglob('*')):
        if (
            path.suffix.lower() not in ('.json', '.yaml', '.yml')
            or not path.is_file()
        ):
            continue
        if any(part in build.FOREIGN or part.startswith('.') for part in
               path.relative_to(directory).parts[:-1]):
            continue
        try:
            if path.stat().st_size > 2_000_000:
                continue
            yield path, path.read_text(errors='replace')
        except OSError:
            continue


def _collections(data: Any, key: Any, depth: Any = 0) -> Any:
    """Every value stored under key anywhere in parsed data."""
    if depth > 12:
        return
    if isinstance(data, dict):
        for name, value in data.items():
            if name == key:
                yield value
            yield from _collections(value, key, depth + 1)
    elif isinstance(data, list):
        for value in data:
            yield from _collections(value, key, depth + 1)


def world_items(directory: Path) -> Any:
    """Distinct item ids in the world files' "items" collections, or None if
    none parse."""
    try:
        import yaml
    except ImportError:
        yaml = None
    found: set[str] = set()
    parsed = False
    for path, text in _data_files(directory):
        try:
            data = (json.loads(text) if path.suffix.lower() == '.json'
                    else yaml.safe_load(text) if yaml else None)
        # Any unparsable file is simply not a world file.
        except Exception:
            continue
        for collection in _collections(data, 'items'):
            if isinstance(collection, (dict, list)):
                parsed = True
                found.update(_item_ids(collection))
    return sorted(found) if parsed else None


def _item_ids(collection: Any) -> Any:
    """The ids of one "items" collection: a mapping's keys, or a list of ids or
    of objects with an id (or a name)."""
    if isinstance(collection, dict):
        return {str(k) for k in collection}
    ids = set()
    for entry in collection:
        if isinstance(entry, (str, int)):
            ids.add(str(entry))
        elif isinstance(entry, dict):
            ident = entry.get('id', entry.get('name'))
            if ident is not None:
                ids.add(str(ident))
    return ids


# Display names are not in the protocol: they come from the world file or the
# id.
def name_candidates(directory: Path, identifier: str) -> Any:
    """Return the display names an identifier may have."""
    short = identifier.rsplit('.', 1)[-1]
    names = []
    for path, text in _data_files(directory):
        for key in dict.fromkeys((identifier, short)):
            for match in re.finditer(
                r'["\']?' + re.escape(key) + r'["\']?\s*:', text
            ):
                window = text[match.end():match.end() + 400]
                found = re.search(
                    r'["\']?name["\']?\s*:\s*["\']([^"\'\n]+)["\']', window
                )
                if not found:
                    found = re.search(r'\bname:\s*([^\n#]+)', window)
                if found:
                    names.append(found.group(1).strip())
    names.append(short.replace('_', ' ').replace('-', ' ').title())
    out = []
    for name in names:
        if name and name.lower() != identifier.lower() and name not in out:
            out.append(name)
    return out

"""Reading RFC 42TAP replies: the ERR form, JSON payloads, a well-formed LOOK,
the WHO player count, and a connected client."""
import json
import re
from typing import Any, Optional

from tests.case_kit import clip

from .server import Client


ERR = re.compile(r'^ERR \d{3}( \S.*)?$')


LONG_LINE = 2048


def short_reply(text: Optional[str], limit: int = 110) -> str:
    """Return a reply on one line, clipped."""
    if text is None:
        return 'no reply'
    text = str(text).replace('\n', ' | ')
    return clip(text, limit)


def reply_json(reply: Optional[str]) -> Any:
    """The JSON value after 'OK ', or None."""
    if not reply or not reply.startswith('OK '):
        return None
    try:
        return json.loads(reply[3:])
    except ValueError:
        return None


def valid_look(look: Any) -> Any:
    """Whether a LOOK reply has the room fields the RFC requires."""
    room = look.get('room') if isinstance(look, dict) else None
    return (
        isinstance(room, dict)
        and isinstance(room.get('id'), str)
        and isinstance(room.get('name'), str)
        and isinstance(room.get('description'), str)
        and isinstance(room.get('exits'), dict)
        and all(
            isinstance(look.get(key), list)
            for key in ('players', 'items', 'npcs')
        )
    )


def player_count(reply: Optional[str]) -> Any:
    """The server-wide player count of a WHO reply, in either accepted
    format."""
    if not reply:
        return None
    match = re.match(r'^OK players=(\d+)$', reply)
    if match:
        return int(match.group(1))
    value = reply_json(reply)
    if isinstance(value, dict) and isinstance(value.get('server'), int):
        return value['server']
    return None


def connect(port: int, name: str, nodelay: Any = False) -> Any:
    """(client, CONNECT reply)."""
    client = Client(port, nodelay=nodelay)
    return client, client.command(f'CONNECT {name}')

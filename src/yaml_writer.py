"""Render supported Python values as readable YAML block documents."""

import json


INDENT_WIDTH = 2
DECIMAL_CHUNK_DIGITS = 9
DECIMAL_CHUNK_BASE = 10 ** DECIMAL_CHUNK_DIGITS
ZERO = 0
MAX_SIMPLE_KEY_LENGTH = 1024
UNSAFE_KEY_RANGES = (
    range(0x7F, 0xA0),
    range(0xD800, 0xE000),
    range(0xFFFE, 0x10000),
)
YAML_11_LINE_SEPARATORS = "\u2028\u2029"


def _decimal_int(value: int) -> str:
    """Convert a nonnegative integer without Python's int-to-str limit."""
    if not value:
        return "0"
    chunks = []
    while value:
        value, chunk = divmod(value, DECIMAL_CHUNK_BASE)
        chunks.append(chunk)
    head = str(chunks.pop())
    tail = (str(chunk).zfill(DECIMAL_CHUNK_DIGITS)
            for chunk in reversed(chunks))
    return head + "".join(tail)


def _quote_key(key: str) -> str:
    """Quote a string exactly as JSON, rejecting unsafe raw YAML chars."""
    quoted = json.dumps(key, ensure_ascii=False)
    for character in quoted:
        point = ord(character)
        if (character in YAML_11_LINE_SEPARATORS or
                any(point in item for item in UNSAFE_KEY_RANGES)):
            raise ValueError("key contains a character unsafe in YAML 1.1/1.2")
    return quoted


def _mapping_prefix(key: str, indent: int) -> str:
    """Use an explicit YAML key when its JSON spelling is too long."""
    quoted = _quote_key(key)
    if len(quoted) > MAX_SIMPLE_KEY_LENGTH:
        return "? " + quoted + "\n" + " " * indent + ": "
    return quoted + ": "


def _schedule_children(value: object, indent: int, stack: list) -> None:
    """Schedule a container's children in their original order."""
    if isinstance(value, dict):
        for key, child in reversed(value.items()):
            if not isinstance(key, str):
                raise ValueError("mapping keys must be strings")
            prefix = _mapping_prefix(key, indent)
            stack.append(("value", child, indent, prefix))
    else:
        for child in reversed(value):
            stack.append(("value", child, indent, "- "))


def _emit_value(value: object, indent: int, prefix: str, stack: list,
                active: set, lines: list) -> None:
    """Emit one value and schedule any nested nonempty container."""
    if type(value) is int:
        if value < ZERO:
            raise ValueError("integers must be nonnegative")
        lines.append(" " * indent + prefix + _decimal_int(value))
        return
    if not isinstance(value, (list, dict)):
        raise ValueError("unsupported value type: " + type(value).__name__)
    if not value:
        token = "[]" if isinstance(value, list) else "{}"
        lines.append(" " * indent + prefix + token)
        return
    if id(value) in active:
        raise ValueError("cyclic containers cannot be represented")
    active.add(id(value))
    if prefix:
        lines.append(" " * indent + prefix.rstrip())
        indent += INDENT_WIDTH
    stack.append(("leave", value, indent, ""))
    _schedule_children(value, indent, stack)


def format_yaml(value: object) -> str:
    """Return a newline-terminated YAML document for a supported value.

    Containers are traversed iteratively. Reused subcontainers are allowed,
    but cyclic containers and unsafe JSON-quoted mapping keys are rejected.
    """
    lines = []
    active = set()
    stack = [("value", value, ZERO, "")]
    while stack:
        action, current, indent, prefix = stack.pop()
        if action == "leave":
            active.remove(id(current))
        else:
            _emit_value(current, indent, prefix, stack, active, lines)
    return "\n".join(lines) + "\n"

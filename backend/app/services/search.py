"""Helpers shared by services that search text."""


def escape_like(text: str) -> str:
    """Make %, _ and backslashes in the search text match themselves, not act as wildcards."""
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def contains_pattern(text: str) -> str:
    """An ILIKE pattern matching `text` anywhere. Use with escape="\\\\"."""
    return f"%{escape_like(text.strip())}%"

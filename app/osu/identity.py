import re
from urllib.parse import unquote


def player_name(text: str) -> str:
    """Accept a display name, ID, @handle or an osu! profile URL."""
    text = text.strip()
    profile = re.fullmatch(
        r"(?:https?://)?osu\.ppy\.sh/(?:users|u)/([^/?#]+)(?:/[^?#]*)?(?:[?#].*)?",
        text,
        re.IGNORECASE,
    )
    name = unquote(profile[1]) if profile else text
    name = name.lstrip("@").strip()
    if (
        not name
        or len(name) > 64
        or name in {".", ".."}
        or re.search(r"[/\\?#:@\x00-\x1f]", name)
        or (name.isdigit() and (not name.isascii() or int(name) > 2**63 - 1))
    ):
        return ""
    return name

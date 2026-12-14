"""Validation of `PATCH /players/me`: the display name, the avatar and the faction."""

ELEMENTS = ("fire", "water", "nature", "air", "earth")  # the factions a player can join
NAME_MAX = 30
AVATAR_MAX = 40


def _printable(text: str) -> bool:
    """True when the text has no control character (newline, NUL, escape...)."""
    return text.isprintable()


def profile_changes(body: dict) -> tuple[dict, str | None]:
    """Turn the request body into the columns to change.

    Only `display_name`, `avatar` and `faction` are read; any other field is ignored.

    :return: (changes, None) or ({}, message) when a field is invalid or nothing can be changed
    """
    changes: dict = {}
    if "display_name" in body:
        name = body["display_name"]  # null clears it
        if name is not None:
            if (
                not isinstance(name, str)
                or not 1 <= len(name.strip()) <= NAME_MAX
                or not _printable(name)
            ):
                return {}, f"display_name must be null or 1-{NAME_MAX} printable characters"
        changes["display_name"] = name.strip() if name else None
    if "avatar" in body:
        avatar = body["avatar"]
        if (
            not isinstance(avatar, str)
            or not 1 <= len(avatar.strip()) <= AVATAR_MAX
            or not _printable(avatar)
        ):
            return {}, f"avatar must be a string of 1-{AVATAR_MAX} printable characters"
        changes["avatar"] = avatar.strip()
    if "faction" in body:
        faction = body["faction"]  # null clears it
        if faction is not None and faction not in ELEMENTS:
            return {}, "faction must be null or one of: " + ", ".join(ELEMENTS)
        changes["faction"] = faction
    if not changes:
        return {}, "nothing to update"
    return changes, None

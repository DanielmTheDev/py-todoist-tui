"""Text meant to be copied verbatim: markdown code, inline or fenced."""

import re

# Fences first, so the ticks inside one are never rematched as inline code. A
# fence closes on a run as long as its opener, and its first line is its
# language tag when anything follows it.
_CODE = re.compile(
    r"(?P<ticks>`{3,})(?:[^\n`]*\n)?(?P<fence>.*?)(?P=ticks)"
    r"|`(?P<inline>[^`\n]+)`",
    re.DOTALL,
)


def snippets(text: str) -> list[str]:
    """Each code span or block in `text`, in reading order, without its ticks."""
    found = (_unwrapped(m) for m in _CODE.finditer(text))
    return [s for s in found if s.strip()]


def _unwrapped(match: re.Match[str]) -> str:
    """A fence keeps its indentation; inline code loses the padding spaces
    markdown lets it sit between its ticks with."""
    if match.group("fence") is not None:
        return match.group("fence").strip("\n")
    return match.group("inline").strip(" ")

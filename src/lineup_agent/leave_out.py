"""The topics the user never wants brought up unasked (``DREAMS_LEAVE_OUT``): one sentence
for every model call that writes for the user without being asked about them (the system
prompt, the meals' estimates and advice), beside the dreams' and foresight's own rules
(``dreams.framing``)."""

from __future__ import annotations

from collections.abc import Iterable


def topics(leave_out: Iterable[str]) -> list[str]:
    return [" ".join(topic.split()) for topic in leave_out if topic.strip()]


def rule(leave_out: Iterable[str]) -> str:
    """The sentence, or "" when the user named no topic."""
    named = topics(leave_out)
    if not named:
        return ""
    return (
        f"Never bring up {', '.join(named)} unless the user asks about it first: not in a "
        "suggestion, a summary, a briefing or a remark."
    )

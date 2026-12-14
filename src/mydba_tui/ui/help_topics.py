"""
Which help topic belongs to what is on screen.

A screen, view or detail window declares its topic with the ``help_topic``
decorator; the declaration is also a registry, so the tests know every declared
topic and fail when a file is missing for one (or a view declares none).

``F1`` calls ``resolve_topic(screen)``: a detail window gives its own topic; otherwise
the first declared view above the focused widget; otherwise the screen's own (the
panel). Focus on a tab bar or outside any view therefore gives the panel, and focus
inside a sub tab gives that tab.

A view whose topic depends on state (the object type and tab in the Object Browser,
the sub tab of a detail window) defines ``help_topic_id()`` and declares the set of
ids it can return with ``topics=(...)``.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, TypeVar

from textual.screen import ModalScreen, Screen
from textual.widget import Widget

DEFAULT_TOPIC = "getting-started/first-steps"

# Attribute names are specific on purpose: Textual has a ``HELP`` class variable and
# many plain names (see the project notes on reserved attribute names).
_ATTR_TOPIC = "MYDBA_HELP_TOPIC"
_ATTR_FALLBACK = "MYDBA_HELP_FALLBACK"
_ATTR_TOPICS = "MYDBA_HELP_TOPICS"

_T = TypeVar("_T", bound=type)

# topic id -> qualified names (module.Class) of the classes that declare it
_REGISTRY: dict[str, set[str]] = {}
# topic id -> declared fallback id (the first one declared wins)
_FALLBACKS: dict[str, str] = {}


@dataclass(frozen=True)
class HelpTarget:
    """What ``F1`` opens: a topic id and the declared fallback for it."""

    topic_id: str
    fallback: str | None = None


def help_topic(
    topic: str | None = None, *, fallback: str | None = None, topics: tuple[str, ...] = ()
) -> Callable[[_T], _T]:
    """Declare the help topic of a screen, view or window.

    ``topic`` is the id (``administration/process-list``). ``fallback`` is the topic
    to show when the file for ``topic`` is missing. A class whose topic depends on
    state passes ``topics=(...)`` (every id it can return) and defines
    ``help_topic_id()``.
    """
    if topic is None and not topics:
        raise ValueError("help_topic needs a topic or topics=(...)")

    def decorate(cls: _T) -> _T:
        ids = ([topic] if topic else []) + list(topics)
        for topic_id in ids:
            _REGISTRY.setdefault(topic_id, set()).add(f"{cls.__module__}.{cls.__qualname__}")
            if fallback and topic_id not in _FALLBACKS:
                _FALLBACKS[topic_id] = fallback
        setattr(cls, _ATTR_TOPIC, topic)
        setattr(cls, _ATTR_FALLBACK, fallback)
        setattr(cls, _ATTR_TOPICS, tuple(topics))
        return cls

    return decorate


def registered_topics() -> dict[str, set[str]]:
    """Every declared topic id with the classes that declare it (``module.Class``).

    Classes declared in tests are in it too; the completeness test looks only at
    the ones whose module starts with ``mydba_tui``.
    """
    return {k: set(v) for k, v in _REGISTRY.items()}


def declared_fallback(topic_id: str) -> str | None:
    """The fallback declared for a topic id, if any."""
    return _FALLBACKS.get(topic_id)


def _declared(widget: object) -> bool:
    return bool(getattr(type(widget), _ATTR_TOPIC, None) or getattr(type(widget), _ATTR_TOPICS, ()))


def _target_of(widget: object) -> HelpTarget | None:
    """The target a declared widget gives now (its dynamic id, else its own)."""
    if not _declared(widget):
        return None
    fallback = getattr(type(widget), _ATTR_FALLBACK, None)
    dynamic: Any = getattr(widget, "help_topic_id", None)
    topic_id: str | None = dynamic() if callable(dynamic) else None
    if topic_id is None:
        topic_id = getattr(type(widget), _ATTR_TOPIC, None)
    if topic_id is None:
        return None
    return HelpTarget(topic_id, fallback or declared_fallback(topic_id))


def resolve_topic(screen: Screen[Any]) -> HelpTarget:
    """The help target for the screen on view and the part that has focus."""
    if isinstance(screen, ModalScreen):
        own = _target_of(screen)
        if own is not None:
            return own
    node: Widget | None = screen.focused
    while node is not None and node is not screen:
        found = _target_of(node)
        if found is not None:
            return found
        parent = node.parent
        node = parent if isinstance(parent, Widget) else None
    own = _target_of(screen)
    if own is not None:
        return own
    return HelpTarget(DEFAULT_TOPIC)

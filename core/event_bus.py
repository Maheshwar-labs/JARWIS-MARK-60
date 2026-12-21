"""
core/event_bus.py — Lightweight thread-safe pub/sub Event Bus for JARVIS.

Decouples CEMA emotional shifts, Focus Lock, MCP server lifecycle, Memory Graph
updates, Policy audit alerts, and UI telemetry without circular imports.
"""
from __future__ import annotations

import threading
import time
from collections import defaultdict, deque
from dataclasses import dataclass, field
from typing import Any, Callable


@dataclass(frozen=True)
class Event:
    topic: str
    payload: dict[str, Any] = field(default_factory=dict)
    source: str = "system"
    ts: float = field(default_factory=time.time)


class EventBus:
    def __init__(self, max_history: int = 80) -> None:
        self._lock = threading.RLock()
        self._subs: dict[str, list[Callable[[Event], None]]] = defaultdict(list)
        self._history: deque[Event] = deque(maxlen=max_history)

    def subscribe(self, topic: str, handler: Callable[[Event], None]) -> Callable[[], None]:
        """Subscribe to an exact topic or '*' wildcard. Returns an unsubscribe fn."""
        with self._lock:
            if handler not in self._subs[topic]:
                self._subs[topic].append(handler)

        def unsub() -> None:
            with self._lock:
                try:
                    self._subs[topic].remove(handler)
                except ValueError:
                    pass

        return unsub

    def publish(self, topic: str, payload: dict[str, Any] | None = None, *, source: str = "system") -> Event:
        ev = Event(topic=topic, payload=dict(payload or {}), source=source)
        with self._lock:
            self._history.append(ev)
            handlers = list(self._subs.get(topic, ())) + list(self._subs.get("*", ()))
        for fn in handlers:
            try:
                fn(ev)
            except Exception as e:
                print(f"[EventBus] subscriber error on '{topic}': {type(e).__name__}: {e}")
        return ev

    def recent(self, topic: str = "", limit: int = 20) -> list[dict[str, Any]]:
        with self._lock:
            items = list(self._history)
        if topic:
            items = [e for e in items if e.topic == topic]
        return [
            {"topic": e.topic, "source": e.source, "ts": round(e.ts, 2), "payload": e.payload}
            for e in items[-limit:]
        ]


_BUS = EventBus()


def get() -> EventBus:
    return _BUS


def publish(topic: str, payload: dict[str, Any] | None = None, *, source: str = "system") -> Event:
    return _BUS.publish(topic, payload, source=source)


def subscribe(topic: str, handler: Callable[[Event], None]) -> Callable[[], None]:
    return _BUS.subscribe(topic, handler)

"""Design-pattern implementation examples (Strategy and Observer)."""
from __future__ import annotations

from typing import Callable, List


class EventEmitter:
    def __init__(self) -> None:
        self._listeners: List[Callable[[object], None]] = []

    def subscribe(self, fn: Callable[[object], None]) -> None:
        self._listeners.append(fn)

    def emit(self, payload: object) -> int:
        for fn in self._listeners:
            fn(payload)
        return len(self._listeners)

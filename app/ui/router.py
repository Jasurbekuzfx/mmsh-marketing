"""Module registry and QStackedWidget router."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QStackedWidget, QWidget


@dataclass(frozen=True, slots=True)
class ModuleDescriptor:
    key: str
    title: str
    icon_text: str
    subtitle: str
    factory: Callable[[], QWidget]


class ModuleRouter(QObject):
    """Lazily instantiates and routes between application module views."""

    route_changed = Signal(ModuleDescriptor)

    def __init__(self, stack: QStackedWidget, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._stack = stack
        self._descriptors: dict[str, ModuleDescriptor] = {}
        self._views: dict[str, QWidget] = {}
        self._current_key: str | None = None

    def register(self, descriptor: ModuleDescriptor) -> None:
        self._descriptors[descriptor.key] = descriptor

    @property
    def descriptors(self) -> list[ModuleDescriptor]:
        return list(self._descriptors.values())

    @property
    def current_key(self) -> str | None:
        return self._current_key

    def navigate(self, key: str) -> QWidget:
        if key not in self._descriptors:
            raise KeyError(f"Unknown module route: {key}")

        descriptor = self._descriptors[key]
        if key not in self._views:
            view = descriptor.factory()
            self._views[key] = view
            self._stack.addWidget(view)

        view = self._views[key]
        self._stack.setCurrentWidget(view)
        self._current_key = key
        self.route_changed.emit(descriptor)
        return view

    def get_loaded_views(self) -> list[QWidget]:
        return list(self._views.values())

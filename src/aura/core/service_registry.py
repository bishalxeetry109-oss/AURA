"""Explicit service registry with ordered startup and reverse teardown."""
from __future__ import annotations

import threading
from collections.abc import Iterator
from typing import Any


class ServiceRegistry:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._services: dict[str, Any] = {}
        self._started = False

    def register(self, name: str, service: Any) -> Any:
        with self._lock:
            self._services[name] = service
        return service

    def get(self, name: str, default: Any = None) -> Any:
        with self._lock:
            return self._services.get(name, default)

    def require(self, name: str) -> Any:
        with self._lock:
            try:
                return self._services[name]
            except KeyError as exc:
                raise KeyError(f"Service is not registered: {name}") from exc

    def resolve(self, service_type: type) -> Any:
        with self._lock:
            for service in self._services.values():
                if isinstance(service, service_type):
                    return service
        raise KeyError(f"No registered service of type {service_type.__name__}")

    def has(self, name: str) -> bool:
        with self._lock:
            return name in self._services

    def names(self) -> list[str]:
        with self._lock:
            return list(self._services)

    def services(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._services)

    def start_all(self) -> None:
        if self._started:
            return
        for name, service in self.services().items():
            start = getattr(service, "start", None)
            if callable(start):
                try:
                    start()
                except Exception as exc:
                    raise RuntimeError(f"Service '{name}' failed to start: {exc}") from exc
        self._started = True

    def shutdown_all(self) -> None:
        errors: list[str] = []
        for name, service in reversed(list(self.services().items())):
            for method_name in ("shutdown", "close", "dispose"):
                method = getattr(service, method_name, None)
                if callable(method):
                    try:
                        method()
                    except Exception as exc:
                        errors.append(f"{name}.{method_name}: {type(exc).__name__}: {exc}")
                    break
        self._started = False
        if errors:
            import logging

            logging.getLogger(__name__).warning("Service shutdown issues: %s", "; ".join(errors))

    def __contains__(self, name: object) -> bool:
        return isinstance(name, str) and self.has(name)

    def __iter__(self) -> Iterator[str]:
        return iter(self.names())

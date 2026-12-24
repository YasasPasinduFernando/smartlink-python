"""Notification helper — works headless via logging when Qt/notify unavailable."""

from __future__ import annotations

import logging
from collections.abc import Callable

logger = logging.getLogger(__name__)


class NotificationService:
    def __init__(
        self,
        enabled: bool = True,
        emitter: Callable[[str, str], None] | None = None,
    ) -> None:
        self.enabled = enabled
        self._emitter = emitter
        self.history: list[tuple[str, str]] = []

    def notify(self, title: str, message: str) -> None:
        self.history.append((title, message))
        if not self.enabled:
            return
        if self._emitter:
            try:
                self._emitter(title, message)
                return
            except Exception as exc:  # noqa: BLE001
                logger.debug("Notification emitter failed: %s", exc)
        logger.info("NOTIFY %s — %s", title, message)

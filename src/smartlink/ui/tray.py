"""System tray — keeps monitoring while the main window is hidden."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtGui import QAction, QColor, QIcon, QPixmap
from PySide6.QtWidgets import QMenu, QSystemTrayIcon


def _make_icon() -> QIcon:
    pix = QPixmap(64, 64)
    pix.fill(QColor("#1f6f56"))
    return QIcon(pix)


class SmartLinkTray(QSystemTrayIcon):
    connect_requested = Signal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(_make_icon(), parent)
        self.setToolTip("SmartLink")
        self._menu = QMenu()
        self.action_open = QAction("Open dashboard")
        self.action_pause = QAction("Pause auto-switch")
        self.action_quit = QAction("Quit")
        self._network_actions: list[QAction] = []
        self._rebuild_base()
        self.setContextMenu(self._menu)
        self.show()

    def _rebuild_base(self) -> None:
        self._menu.clear()
        self._menu.addAction(self.action_open)
        self._menu.addAction(self.action_pause)
        self._menu.addSeparator()
        self._networks_menu = self._menu.addMenu("Quick connect")
        self._menu.addSeparator()
        self._menu.addAction(self.action_quit)

    def set_networks(self, networks: list[tuple[str, str]]) -> None:
        """networks: list of (connection_id, label)."""
        self._networks_menu.clear()
        self._network_actions.clear()
        for cid, label in networks:
            action = QAction(label)
            action.triggered.connect(lambda checked=False, c=cid: self.connect_requested.emit(c))
            self._networks_menu.addAction(action)
            self._network_actions.append(action)

    def update_tooltip(self, network: str, speed: str, budget: str) -> None:
        self.setToolTip(f"SmartLink\n{network}\n{speed}\n{budget}")

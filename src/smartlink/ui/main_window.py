"""Main application window with sidebar navigation."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QStatusBar,
    QVBoxLayout,
    QWidget,
)

from smartlink.models.network import NetworkStatus
from smartlink.models.settings import AppSettings
from smartlink.ui.pages.analytics import AnalyticsPage
from smartlink.ui.pages.dashboard import DashboardPage
from smartlink.ui.pages.networks import NetworksPage
from smartlink.ui.pages.settings_page import SettingsPage
from smartlink.ui.themes import load_theme
from smartlink.workers.controller import SmartLinkController
from smartlink.workers.ipc import DaemonStatus


class MainWindow(QMainWindow):
    def __init__(
        self,
        controller: SmartLinkController | None = None,
        *,
        gui_only: bool = False,
    ) -> None:
        super().__init__()
        self.controller = controller
        self.gui_only = gui_only
        self.setWindowTitle("SmartLink" + (" (GUI-only)" if gui_only else ""))
        self.resize(1100, 720)
        theme = controller.settings.theme if controller else "dark"
        self._apply_theme(theme)

        root = QWidget()
        root.setObjectName("centralRoot")
        self.setCentralWidget(root)
        layout = QHBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)

        sidebar = QWidget()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(200)
        side = QVBoxLayout(sidebar)
        brand = QLabel("SmartLink")
        brand.setObjectName("brand")
        side.addWidget(brand)
        mode = QLabel("Daemon viewer" if gui_only else "Intelligent Network Manager")
        mode.setObjectName("muted")
        side.addWidget(mode)
        self.nav_buttons: list[QPushButton] = []
        for i, name in enumerate(["Dashboard", "Networks", "Analytics", "Settings"]):
            btn = QPushButton(name)
            btn.setObjectName("navButton")
            btn.setCheckable(True)
            btn.clicked.connect(lambda checked=False, idx=i: self._navigate(idx))
            side.addWidget(btn)
            self.nav_buttons.append(btn)
        side.addStretch(1)
        layout.addWidget(sidebar)

        self.stack = QStackedWidget()
        self.dashboard = DashboardPage()
        self.networks = NetworksPage()
        self.analytics = AnalyticsPage()
        self.settings_page = SettingsPage()
        self.stack.addWidget(self.dashboard)
        self.stack.addWidget(self.networks)
        self.stack.addWidget(self.analytics)
        self.stack.addWidget(self.settings_page)
        layout.addWidget(self.stack, stretch=1)

        self.setStatusBar(QStatusBar())
        self._navigate(0)

        self.dashboard.connect_requested.connect(self._connect)
        self.dashboard.pause_toggled.connect(self._pause)
        self.networks.connect_requested.connect(self._connect)
        self.networks.meta_saved.connect(self._save_meta)
        self.settings_page.settings_saved.connect(self._save_settings)
        if controller:
            self.settings_page.load_settings(controller.settings)
            controller.add_listener(self._on_status)
        else:
            self.settings_page.setEnabled(False)
            self.networks.setEnabled(False)
            self.statusBar().showMessage(
                "GUI-only mode: monitoring runs in the daemon. Closing this window does not stop it."
            )

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._refresh_analytics)
        self.timer.start(5000)

        # Close to tray / hide — monitoring continues (daemon or embedded)
        self._force_quit = False

    def _apply_theme(self, name: str) -> None:
        self.setStyleSheet(load_theme(name))

    def _navigate(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        for i, btn in enumerate(self.nav_buttons):
            btn.setChecked(i == index)

    def _on_status(self, status: NetworkStatus) -> None:
        if not self.controller:
            return
        self.dashboard.update_status(status, self.controller.budget.estimated_savings_bytes)
        self.networks.set_profiles(status.available)
        msg = status.message or ""
        active = status.active_connection.name if status.active_connection else "—"
        extras = []
        if status.single_adapter:
            extras.append("single-adapter")
        if status.vpn_active:
            extras.append("VPN")
        if status.leak_warning:
            extras.append("standby-leak-risk")
        suffix = f" · {', '.join(extras)}" if extras else ""
        self.statusBar().showMessage(f"{active} · {msg}{suffix}")
        if status.leak_warning:
            self.dashboard.set_warning(status.leak_warning)
        else:
            self.dashboard.set_warning("")

    def apply_daemon_status(self, st: DaemonStatus) -> None:
        """Update dashboard from daemon IPC without a local controller."""
        fake = NetworkStatus(
            auto_switch_paused=st.auto_paused,
            dry_run=st.dry_run,
            simulation=st.simulation,
            message=st.decision,
            instantaneous_rx_mbps=st.instantaneous_rx_mbps,
            instantaneous_tx_mbps=st.instantaneous_tx_mbps,
            remaining_budget_bytes=st.remaining_budget_bytes,
            leak_warning=st.leak_warning,
            vpn_active=st.vpn_active,
        )
        # Minimal active label via message path
        from smartlink.models.network import ConnectionProfile

        if st.active_name:
            fake.active_connection = ConnectionProfile(
                id=st.active_id or st.active_name,
                name=st.active_name,
                is_active=True,
            )
        if st.capacity_mbps is not None:
            from smartlink.models.enums import ReachabilityState
            from smartlink.models.network import NetworkMeasurement

            fake.latest_measurement = NetworkMeasurement(
                connection_id=st.active_id or "",
                interface=None,
                download_mbps=st.capacity_mbps,
                reachability=ReachabilityState.OK,
                is_capacity_estimate=True,
            )
        self.dashboard.update_status(fake, 0)
        self.dashboard.set_warning(st.leak_warning or "")
        self.statusBar().showMessage(
            f"{st.active_name or '—'} · {st.decision} · daemon (GUI will not stop monitoring)"
        )

    def _connect(self, connection_id: str) -> None:
        if self.gui_only or not self.controller:
            QMessageBox.information(
                self,
                "SmartLink",
                "Connect from the embedded app or use nmcli while the daemon runs.\n"
                "GUI-only mode does not perform switches (safety).",
            )
            return
        ok = self.controller.manual_connect(connection_id)
        if not ok:
            QMessageBox.warning(
                self,
                "SmartLink",
                f"Could not connect to {connection_id}.\n"
                "If a VPN owns the default route, switching is blocked by policy.",
            )

    def _pause(self, paused: bool) -> None:
        if self.gui_only or not self.controller:
            QMessageBox.information(self, "SmartLink", "Pause/resume requires embedded mode.")
            return
        if paused:
            self.controller.engine.pause()
        else:
            self.controller.engine.resume()
        self.controller.refresh_status()

    def _save_meta(self, meta: dict) -> None:
        if not self.controller:
            return
        self.controller.db.upsert_connection_meta(meta)
        self.controller.refresh_status()

    def _save_settings(self, settings: AppSettings) -> None:
        if not self.controller:
            return
        self.controller.settings = settings
        self.controller.engine.settings = settings.switching
        self.controller.monitor.settings = settings.monitoring
        self.controller.notifier.enabled = settings.notifications_enabled
        self.controller.budget.set_emergency_override(settings.data_budget.emergency_override)
        self.controller.budget.settings = settings.data_budget
        self.controller.save_settings()
        self._apply_theme(settings.theme)
        QMessageBox.information(
            self,
            "SmartLink",
            "Settings saved. Simulation/live backend changes apply on next restart.",
        )

    def _refresh_analytics(self) -> None:
        if not self.controller:
            return
        events = self.controller.db.list_switch_events(50)
        self.analytics.set_switch_events(events)
        limited = [p for p in self.controller.state.status.available if p.is_limited]
        rows = []
        if limited:
            end = datetime.now(UTC).date()
            start = end - timedelta(days=30)
            rows = self.controller.db.daily_usage_rows(limited[0].id, start, end)
        self.analytics.set_usage_rows(rows, self.controller.budget.estimated_savings_bytes)

    def closeEvent(self, event) -> None:  # noqa: N802
        if self._force_quit:
            # Never stop an external daemon from GUI-only quit
            if self.controller and not self.gui_only:
                # Embedded: aboutToQuit in app.py also shuts down; avoid double-stop
                pass
            event.accept()
            return
        self.hide()
        event.ignore()

    def request_quit(self) -> None:
        """Quit the GUI process only. Daemon keeps running if separate."""
        self._force_quit = True
        self.close()
        from PySide6.QtWidgets import QApplication

        app = QApplication.instance()
        if app:
            app.quit()

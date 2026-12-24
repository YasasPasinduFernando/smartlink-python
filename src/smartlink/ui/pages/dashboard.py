"""Dashboard page."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from smartlink.models.network import NetworkStatus


class DashboardPage(QWidget):
    connect_requested = Signal(str)
    pause_toggled = Signal(bool)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._build()

    def _build(self) -> None:
        root = QVBoxLayout(self)
        title = QLabel("Dashboard")
        title.setObjectName("pageTitle")
        root.addWidget(title)
        subtitle = QLabel("Prefer unlimited networks; protect limited mobile data.")
        subtitle.setObjectName("muted")
        root.addWidget(subtitle)
        self.warning = QLabel("")
        self.warning.setObjectName("muted")
        self.warning.setWordWrap(True)
        self.warning.setStyleSheet("color: #d4a017;")
        root.addWidget(self.warning)

        grid = QGridLayout()
        self.card_network = self._metric_card("Current network", "—")
        self.card_speed = self._metric_card("Estimated capacity", "—")
        self.card_rates = self._metric_card("Instantaneous traffic", "—")
        self.card_latency = self._metric_card("Latency / signal / stability", "—")
        self.card_auto = self._metric_card("Auto-switching", "—")
        self.card_data = self._metric_card("Data-saving / budget", "—")
        self.card_adapters = self._metric_card("Adapters", "—")
        cards = [
            self.card_network,
            self.card_speed,
            self.card_rates,
            self.card_latency,
            self.card_auto,
            self.card_data,
            self.card_adapters,
        ]
        for i, card in enumerate(cards):
            grid.addWidget(card, i // 3, i % 3)
        root.addLayout(grid)

        row = QHBoxLayout()
        self.network_combo = QComboBox()
        self.connect_btn = QPushButton("Connect")
        self.connect_btn.setObjectName("primary")
        self.pause_btn = QPushButton("Pause auto-switch")
        self.connect_btn.clicked.connect(self._emit_connect)
        self.pause_btn.clicked.connect(self._emit_pause)
        row.addWidget(self.network_combo, stretch=1)
        row.addWidget(self.connect_btn)
        row.addWidget(self.pause_btn)
        root.addLayout(row)
        root.addStretch(1)

    def _metric_card(self, label: str, value: str) -> QFrame:
        frame = QFrame()
        frame.setObjectName("card")
        layout = QVBoxLayout(frame)
        lbl = QLabel(label)
        lbl.setObjectName("muted")
        val = QLabel(value)
        val.setStyleSheet("font-size: 18px; font-weight: 600;")
        layout.addWidget(lbl)
        layout.addWidget(val)
        frame.value_label = val  # type: ignore[attr-defined]
        return frame

    def _emit_connect(self) -> None:
        data = self.network_combo.currentData()
        if data:
            self.connect_requested.emit(str(data))

    def _emit_pause(self) -> None:
        paused = self.pause_btn.text().startswith("Pause")
        self.pause_toggled.emit(paused)
        self.pause_btn.setText("Resume auto-switch" if paused else "Pause auto-switch")

    def set_warning(self, text: str) -> None:
        self.warning.setText(text)
        self.warning.setVisible(bool(text))

    def update_status(self, status: NetworkStatus, savings_bytes: int = 0) -> None:
        active = status.active_connection
        self.card_network.value_label.setText(active.name if active else "Not connected")
        m = status.latest_measurement
        if m and m.download_mbps is not None:
            self.card_speed.value_label.setText(f"{m.download_mbps:.1f} Mbps ↓")
        else:
            self.card_speed.value_label.setText("Sampling…")
        self.card_rates.value_label.setText(
            f"{status.instantaneous_rx_mbps:.1f}↓ / {status.instantaneous_tx_mbps:.1f}↑ Mbps "
            "(traffic, not capacity)"
        )
        if m:
            lat = f"{m.latency_ms:.0f} ms" if m.latency_ms is not None else "—"
            sig = f"{m.signal_strength}%" if m.signal_strength is not None else "—"
            stab = f"{status.stability:.0f}" if status.stability is not None else "—"
            self.card_latency.value_label.setText(f"{lat} / {sig} / stab {stab}")
        auto = "Paused" if status.auto_switch_paused else ("On" if status.auto_switch_enabled else "Off")
        mode = []
        if status.simulation:
            mode.append("simulation")
        if status.dry_run:
            mode.append("dry-run")
        suffix = f" ({', '.join(mode)})" if mode else ""
        self.card_auto.value_label.setText(auto + suffix)
        budget = ""
        if status.remaining_budget_bytes is not None:
            budget = f" · rem {status.remaining_budget_bytes / 1_000_000:.0f} MB"
        self.card_data.value_label.setText(
            f"Saved ~{savings_bytes / 1_000_000:.1f} MB (est.){budget}"
        )
        names = ", ".join(a.name for a in status.adapters if a.is_managed_candidate) or "—"
        if status.single_adapter:
            names = (names + " · single-adapter (SSID switches interrupt sessions)").strip(" ·")
        self.card_adapters.value_label.setText(names)
        if status.probe_bytes_estimate_per_day is not None:
            est = status.probe_bytes_estimate_per_day / 1_000_000
            current = self.card_data.value_label.text()
            self.card_data.value_label.setText(f"{current} · ~{est:.1f} MB/day probes (est.)")
        if status.leak_warning:
            self.set_warning(status.leak_warning)
        if status.vpn_active:
            self.set_warning(
                (self.warning.text() + "\n" if self.warning.text() else "")
                + "VPN/tunnel active — automatic switching suspended."
            )

        current = self.network_combo.currentData()
        self.network_combo.blockSignals(True)
        self.network_combo.clear()
        for p in status.available:
            label = f"{p.name} [{p.category.value}]"
            self.network_combo.addItem(label, p.id)
        if current:
            idx = self.network_combo.findData(current)
            if idx >= 0:
                self.network_combo.setCurrentIndex(idx)
        self.network_combo.blockSignals(False)

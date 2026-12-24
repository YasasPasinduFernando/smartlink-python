"""Settings page."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from smartlink.models.settings import AppSettings


class SettingsPage(QWidget):
    settings_saved = Signal(object)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        root = QVBoxLayout(self)
        title = QLabel("Settings")
        title.setObjectName("pageTitle")
        root.addWidget(title)

        form = QFormLayout()
        self.min_speed = QDoubleSpinBox()
        self.min_speed.setRange(0.5, 1000)
        self.min_speed.setSuffix(" Mbps")
        self.recovery = QDoubleSpinBox()
        self.recovery.setRange(0.5, 1000)
        self.recovery.setSuffix(" Mbps")
        self.preferred = QDoubleSpinBox()
        self.preferred.setRange(0.5, 1000)
        self.preferred.setSuffix(" Mbps")
        self.interval = QDoubleSpinBox()
        self.interval.setRange(1, 600)
        self.interval.setSuffix(" s")
        self.cooldown = QDoubleSpinBox()
        self.cooldown.setRange(0, 600)
        self.cooldown.setSuffix(" s")
        self.theme = QComboBox()
        self.theme.addItems(["dark", "light"])
        self.dry_run = QCheckBox("Dry-run mode (do not change live connections)")
        self.simulation = QCheckBox("Simulation mode")
        self.notifications = QCheckBox("Desktop notifications")
        self.autostart = QCheckBox("Launch at login (systemd user unit optional)")
        self.emergency = QCheckBox("Emergency data-limit override")
        self.minimize_limited = QCheckBox("Minimize capacity tests on limited networks")
        self.billing_day = QSpinBox()
        self.billing_day.setRange(1, 28)
        self.max_sample_kb = QSpinBox()
        self.max_sample_kb.setRange(16, 20000)
        self.max_sample_kb.setSuffix(" KB")
        self.confirm_kb = QSpinBox()
        self.confirm_kb.setRange(16, 20000)
        self.confirm_kb.setSuffix(" KB")

        form.addRow("Minimum acceptable speed", self.min_speed)
        form.addRow("Recovery threshold", self.recovery)
        form.addRow("Preferred target speed", self.preferred)
        form.addRow("Monitoring interval", self.interval)
        form.addRow("Switching cooldown", self.cooldown)
        form.addRow("Capacity sample cap", self.max_sample_kb)
        form.addRow("Near-threshold confirm sample", self.confirm_kb)
        form.addRow("Billing reset day", self.billing_day)
        form.addRow("Theme", self.theme)
        form.addRow(self.dry_run)
        form.addRow(self.simulation)
        form.addRow(self.notifications)
        form.addRow(self.autostart)
        form.addRow(self.emergency)
        form.addRow(self.minimize_limited)
        root.addLayout(form)

        save = QPushButton("Save settings")
        save.setObjectName("primary")
        save.clicked.connect(self._save)
        root.addWidget(save)
        root.addStretch(1)
        self._settings = AppSettings()

    def load_settings(self, settings: AppSettings) -> None:
        self._settings = settings
        self.min_speed.setValue(settings.switching.min_acceptable_mbps)
        self.recovery.setValue(settings.switching.recovery_threshold_mbps)
        self.preferred.setValue(settings.switching.preferred_target_mbps)
        self.interval.setValue(settings.monitoring.interval_seconds)
        self.cooldown.setValue(settings.switching.cooldown_seconds)
        self.billing_day.setValue(settings.data_budget.billing_reset_day)
        self.theme.setCurrentText(settings.theme)
        self.dry_run.setChecked(settings.dry_run)
        self.simulation.setChecked(settings.simulation_mode)
        self.notifications.setChecked(settings.notifications_enabled)
        self.autostart.setChecked(settings.autostart)
        self.emergency.setChecked(settings.data_budget.emergency_override)
        self.minimize_limited.setChecked(settings.monitoring.minimize_tests_on_limited)
        self.max_sample_kb.setValue(max(16, settings.monitoring.capacity_sample_max_bytes // 1000))
        if hasattr(self, "confirm_kb"):
            self.confirm_kb.setValue(max(16, settings.monitoring.capacity_confirm_bytes // 1000))

    def _save(self) -> None:
        s = self._settings
        s.switching.min_acceptable_mbps = self.min_speed.value()
        s.switching.recovery_threshold_mbps = self.recovery.value()
        s.switching.preferred_target_mbps = self.preferred.value()
        s.monitoring.interval_seconds = self.interval.value()
        s.switching.cooldown_seconds = self.cooldown.value()
        s.monitoring.capacity_sample_max_bytes = self.max_sample_kb.value() * 1000
        s.monitoring.capacity_confirm_bytes = self.confirm_kb.value() * 1000
        s.monitoring.minimize_tests_on_limited = self.minimize_limited.isChecked()
        s.data_budget.billing_reset_day = self.billing_day.value()
        s.data_budget.emergency_override = self.emergency.isChecked()
        s.theme = self.theme.currentText()
        s.dry_run = self.dry_run.isChecked()
        s.simulation_mode = self.simulation.isChecked()
        s.notifications_enabled = self.notifications.isChecked()
        s.autostart = self.autostart.isChecked()
        self.settings_saved.emit(s)

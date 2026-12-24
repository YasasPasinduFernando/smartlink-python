"""Network management page."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from smartlink.models.enums import ConnectionCategory
from smartlink.models.network import ConnectionProfile


class NetworksPage(QWidget):
    meta_saved = Signal(dict)
    connect_requested = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._profiles: list[ConnectionProfile] = []
        root = QVBoxLayout(self)
        title = QLabel("Network management")
        title.setObjectName("pageTitle")
        root.addWidget(title)
        hint = QLabel(
            "Classify saved NetworkManager profiles as unlimited, limited (5G/mobile), "
            "preferred, backup, or disabled. Passwords stay in NetworkManager. "
            "Unsaved scan SSIDs are listed for visibility and are not auto-switched."
        )
        hint.setWordWrap(True)
        hint.setObjectName("muted")
        root.addWidget(hint)

        self.table = QTableWidget(0, 9)
        self.table.setHorizontalHeaderLabels(
            [
                "Name",
                "SSID",
                "Signal",
                "In range",
                "Category",
                "Priority",
                "Limit (MB/mo)",
                "Auto",
                "Active",
            ]
        )
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.itemSelectionChanged.connect(self._load_selected)
        root.addWidget(self.table)

        row = QHBoxLayout()
        self.category = QComboBox()
        for c in ConnectionCategory:
            self.category.addItem(c.value, c.value)
        self.priority = QSpinBox()
        self.priority.setRange(1, 999)
        self.priority.setValue(100)
        self.limit_mb = QSpinBox()
        self.limit_mb.setRange(0, 1_000_000)
        self.limit_mb.setSuffix(" MB")
        self.hard_limit = QCheckBox("Hard limit")
        self.auto_enabled = QCheckBox("Auto-switch")
        self.auto_enabled.setChecked(True)
        save = QPushButton("Save selected")
        save.setObjectName("primary")
        connect = QPushButton("Connect selected")
        save.clicked.connect(self._save)
        connect.clicked.connect(self._connect)
        row.addWidget(QLabel("Category"))
        row.addWidget(self.category)
        row.addWidget(QLabel("Priority"))
        row.addWidget(self.priority)
        row.addWidget(QLabel("Data limit"))
        row.addWidget(self.limit_mb)
        row.addWidget(self.hard_limit)
        row.addWidget(self.auto_enabled)
        row.addWidget(save)
        row.addWidget(connect)
        root.addLayout(row)
        note = QLabel(
            "Connect switches Wi-Fi and may briefly drop this session. "
            "Dry-run mode plans the switch without applying it."
        )
        note.setObjectName("muted")
        note.setWordWrap(True)
        root.addWidget(note)

    def set_profiles(self, profiles: list[ConnectionProfile]) -> None:
        selected = self._selected_id()
        self._profiles = profiles
        self.table.setRowCount(0)
        restore = -1
        for p in profiles:
            r = self.table.rowCount()
            self.table.insertRow(r)
            self.table.setItem(r, 0, QTableWidgetItem(p.name))
            self.table.setItem(r, 1, QTableWidgetItem(p.ssid or "—"))
            sig = f"{p.signal_strength}%" if p.signal_strength is not None else "—"
            self.table.setItem(r, 2, QTableWidgetItem(sig))
            self.table.setItem(r, 3, QTableWidgetItem("yes" if p.in_range or p.is_active else "no"))
            self.table.setItem(r, 4, QTableWidgetItem(p.category.value))
            self.table.setItem(r, 5, QTableWidgetItem(str(p.priority)))
            limit = (
                str(int(p.monthly_data_limit_bytes / 1_000_000))
                if p.monthly_data_limit_bytes
                else "—"
            )
            self.table.setItem(r, 6, QTableWidgetItem(limit))
            self.table.setItem(r, 7, QTableWidgetItem("yes" if p.auto_switch_enabled else "no"))
            self.table.setItem(r, 8, QTableWidgetItem("yes" if p.is_active else ""))
            self.table.item(r, 0).setData(256, p.id)
            if selected and p.id == selected:
                restore = r
        if restore >= 0:
            self.table.selectRow(restore)

    def _selected_id(self) -> str | None:
        rows = self.table.selectionModel().selectedRows() if self.table.selectionModel() else []
        if not rows:
            row = self.table.currentRow()
            if row < 0:
                return None
            item = self.table.item(row, 0)
        else:
            item = self.table.item(rows[0].row(), 0)
        return item.data(256) if item else None

    def _load_selected(self) -> None:
        cid = self._selected_id()
        profile = next((p for p in self._profiles if p.id == cid), None)
        if not profile:
            return
        idx = self.category.findData(profile.category.value)
        if idx >= 0:
            self.category.setCurrentIndex(idx)
        self.priority.setValue(profile.priority)
        if profile.monthly_data_limit_bytes:
            self.limit_mb.setValue(int(profile.monthly_data_limit_bytes / 1_000_000))
        else:
            self.limit_mb.setValue(0)
        self.hard_limit.setChecked(profile.hard_limit)
        self.auto_enabled.setChecked(profile.auto_switch_enabled)

    def _save(self) -> None:
        cid = self._selected_id()
        if not cid:
            return
        if str(cid).startswith("scan:"):
            return
        limit = self.limit_mb.value()
        self.meta_saved.emit(
            {
                "connection_id": cid,
                "name": next((p.name for p in self._profiles if p.id == cid), cid),
                "category": self.category.currentData(),
                "priority": self.priority.value(),
                "auto_switch_enabled": self.auto_enabled.isChecked(),
                "monthly_data_limit_bytes": limit * 1_000_000 if limit > 0 else None,
                "hard_limit": self.hard_limit.isChecked(),
            }
        )

    def _connect(self) -> None:
        cid = self._selected_id()
        if cid:
            self.connect_requested.emit(cid)

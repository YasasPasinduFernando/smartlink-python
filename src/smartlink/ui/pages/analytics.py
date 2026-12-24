"""Analytics page."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QLabel,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)


class AnalyticsPage(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        root = QVBoxLayout(self)
        title = QLabel("Analytics")
        title.setObjectName("pageTitle")
        root.addWidget(title)
        self.summary = QLabel("Local usage estimates — not ISP billing figures.")
        self.summary.setObjectName("muted")
        root.addWidget(self.summary)

        self.switches = QTableWidget(0, 5)
        self.switches.setHorizontalHeaderLabels(
            ["When", "From", "To", "Reason", "Result"]
        )
        self.switches.horizontalHeader().setStretchLastSection(True)
        root.addWidget(QLabel("Switching history"))
        root.addWidget(self.switches)

        self.usage = QTableWidget(0, 3)
        self.usage.setHorizontalHeaderLabels(["Day", "RX bytes", "TX bytes"])
        root.addWidget(QLabel("Daily usage (selected limited network)"))
        root.addWidget(self.usage)

    def set_switch_events(self, events: list[dict]) -> None:
        self.switches.setRowCount(0)
        for e in events:
            r = self.switches.rowCount()
            self.switches.insertRow(r)
            self.switches.setItem(r, 0, QTableWidgetItem(str(e.get("recorded_at", ""))))
            self.switches.setItem(r, 1, QTableWidgetItem(str(e.get("from_connection_id") or "")))
            self.switches.setItem(r, 2, QTableWidgetItem(str(e.get("to_connection_id") or "")))
            self.switches.setItem(r, 3, QTableWidgetItem(str(e.get("reason") or "")))
            result = "ok" if e.get("success") else ("rollback" if e.get("rolled_back") else "fail")
            self.switches.setItem(r, 4, QTableWidgetItem(result))

    def set_usage_rows(self, rows: list[dict], savings_bytes: int = 0) -> None:
        self.summary.setText(
            f"Estimated limited-data savings: ~{savings_bytes / 1_000_000:.1f} MB (local). "
            "Not ISP billing."
        )
        self.usage.setRowCount(0)
        for row in rows:
            r = self.usage.rowCount()
            self.usage.insertRow(r)
            self.usage.setItem(r, 0, QTableWidgetItem(str(row.get("day", ""))))
            self.usage.setItem(r, 1, QTableWidgetItem(str(row.get("rx_bytes", 0))))
            self.usage.setItem(r, 2, QTableWidgetItem(str(row.get("tx_bytes", 0))))

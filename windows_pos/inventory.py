"""Stock levels, stock updates and stock history."""
from PySide6.QtCore import Signal
from PySide6.QtWidgets import (QComboBox, QDialog, QFormLayout, QHBoxLayout, QLineEdit, QSpinBox,
                               QTabWidget, QVBoxLayout, QWidget)

import database as db
from ui_common import button, cell, label, make_table, selected_data, warn


class StockDialog(QDialog):
    def __init__(self, parent, product, mode):
        super().__init__(parent)
        self.product = product
        self.setWindowTitle(f"Stock update - {product['name']}")
        self.setMinimumWidth(380)
        lay = QVBoxLayout(self)
        lay.addWidget(label(f"{product['name']}  (current stock: {product['quantity']})", "H2"))
        form = QFormLayout()
        self.kind = QComboBox()
        self.kind.addItems(["Stock In (add)", "Stock Out (remove)", "Set exact count"])
        self.kind.setCurrentIndex(mode)
        self.qty = QSpinBox()
        self.qty.setRange(0, 10_000_000)
        self.reason = QComboBox()
        self.reason.setEditable(True)
        self.reason.addItems(["New purchase", "Customer return", "Damaged", "Expired", "Lost / stolen",
                              "Stock count correction"])
        self.note = QLineEdit()
        self.note.setPlaceholderText("Optional reference / note")
        form.addRow("Action", self.kind)
        form.addRow("Quantity", self.qty)
        form.addRow("Reason", self.reason)
        form.addRow("Note", self.note)
        lay.addLayout(form)
        row = QHBoxLayout()
        row.addStretch()
        row.addWidget(button("Cancel", slot=self.reject))
        row.addWidget(button("Update stock", "primary", self.save))
        lay.addLayout(row)

    def save(self):
        q = self.qty.value()
        k = self.kind.currentIndex()
        delta = q if k == 0 else -q if k == 1 else q - self.product["quantity"]
        if delta == 0:
            warn(self, "Nothing to change - enter a quantity.")
            return
        try:
            db.adjust_stock(self.product["id"], delta, self.reason.currentText().strip() or "Adjustment",
                            self.note.text().strip())
        except ValueError as e:
            warn(self, str(e))
            return
        self.accept()


class InventoryPage(QWidget):
    changed = Signal()

    def __init__(self):
        super().__init__()
        self.setObjectName("Page")
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        top = QHBoxLayout()
        top.addWidget(label("Inventory", "H1"))
        top.addStretch()
        top.addWidget(button("＋ Stock In", "primary", lambda: self.update_stock(0)))
        top.addWidget(button("－ Stock Out", slot=lambda: self.update_stock(1)))
        top.addWidget(button("Set count", slot=lambda: self.update_stock(2)))
        root.addLayout(top)
        self.banner = label("", "Warn")
        root.addWidget(self.banner)
        tabs = QTabWidget()
        root.addWidget(tabs, 1)

        lv = QWidget()
        ll = QVBoxLayout(lv)
        f = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search products…")
        self.search.textChanged.connect(self.refresh)
        self.filter = QComboBox()
        self.filter.addItems(["All products", "Low stock only"])
        self.filter.currentIndexChanged.connect(self.refresh)
        f.addWidget(self.search, 1)
        f.addWidget(self.filter)
        ll.addLayout(f)
        self.table = make_table(["Product", "Barcode", "Category", "In stock", "Alert level", "Status"], 0)
        ll.addWidget(self.table)
        tabs.addTab(lv, "Stock levels")

        hv = QWidget()
        hl = QVBoxLayout(hv)
        self.hsearch = QLineEdit()
        self.hsearch.setPlaceholderText("Search history by product, reason or reference…")
        self.hsearch.textChanged.connect(self.refresh_history)
        hl.addWidget(self.hsearch)
        self.htable = make_table(["Date", "Product", "Barcode", "Change", "Balance", "Reason", "Reference"], 1)
        hl.addWidget(self.htable)
        tabs.addTab(hv, "Stock history")
        self.refresh()

    def refresh(self, *_):
        rows = db.list_products(self.search.text(), low_only=self.filter.currentIndex() == 1)
        t = self.table
        t.setRowCount(len(rows))
        for r, p in enumerate(rows):
            if p["quantity"] <= 0:
                status, col = "Out of stock", "#D13438"
            elif p["quantity"] <= p["low_stock_level"]:
                status, col = "Low stock", "#CA5010"
            else:
                status, col = "OK", "#107C10"
            t.setItem(r, 0, cell(p["name"], data=p["id"], bold=True))
            t.setItem(r, 1, cell(p["barcode"] or ""))
            t.setItem(r, 2, cell(p["category"] or ""))
            t.setItem(r, 3, cell(p["quantity"], right=True, bold=True))
            t.setItem(r, 4, cell(p["low_stock_level"], right=True))
            t.setItem(r, 5, cell(status, color=col, bold=True))
        low = len(db.list_products(low_only=True))
        self.banner.setText(f"⚠  {low} product(s) are low or out of stock" if low else "")
        self.refresh_history()

    def refresh_history(self, *_):
        rows = db.stock_history(self.hsearch.text())
        t = self.htable
        t.setRowCount(len(rows))
        for r, h in enumerate(rows):
            t.setItem(r, 0, cell(h["created_at"]))
            t.setItem(r, 1, cell(h["product_name"], bold=True))
            t.setItem(r, 2, cell(h["barcode"] or ""))
            t.setItem(r, 3, cell(f"{h['change_qty']:+d}", right=True, bold=True,
                                 color="#107C10" if h["change_qty"] > 0 else "#D13438"))
            t.setItem(r, 4, cell(h["balance"], right=True))
            t.setItem(r, 5, cell(h["reason"] or ""))
            t.setItem(r, 6, cell(h["reference"] or ""))

    def update_stock(self, mode):
        pid = selected_data(self.table)
        if pid is None:
            warn(self, "Select a product in the Stock levels list first.")
            return
        p = db.get_product(pid)
        if p and StockDialog(self, p, mode).exec():
            self.refresh()
            self.changed.emit()

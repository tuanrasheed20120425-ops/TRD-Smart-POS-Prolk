"""Product & category management."""
import os
import random
import shutil
import time

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QIcon, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QFormLayout,
                               QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QSpinBox, QVBoxLayout, QWidget)

import barcode as scanner_hub
import database as db
from ui_common import (button, card, cell, confirm, error, label, make_table, money,
                       selected_data, warn)


def gen_ean13():
    while True:
        base = "200" + "".join(random.choice("0123456789") for _ in range(9))
        s = sum(int(d) * (3 if i % 2 else 1) for i, d in enumerate(base))
        code = base + str((10 - s % 10) % 10)
        if not db.find_product(code):
            return code


class ProductDialog(QDialog):
    def __init__(self, parent, product=None):
        super().__init__(parent)
        self.product = product
        self.image_path = (product or {}).get("image_path") or ""
        self.setWindowTitle("Edit product" if product else "Add product")
        self.setMinimumWidth(460)
        scanner_hub.scan_sink = self.on_phone_scan
        self.finished.connect(self._release_sink)
        p = product or {}
        lay = QVBoxLayout(self)
        form = QFormLayout()
        form.setSpacing(10)
        self.name = QLineEdit(p.get("name", ""))
        self.barcode = QLineEdit(p.get("barcode") or "")
        gen = button("Generate", slot=lambda: self.barcode.setText(gen_ean13()),
                     tip="Create a store barcode (EAN-13) you can print and stick on the item")
        self.barcode.setPlaceholderText("Type, USB-scan or scan with your phone")
        self.scan_note = label("📱 Phone scanner connected? Just scan the product - the barcode fills in here.", "Sub")
        self.scan_note.setWordWrap(True)
        brow = QHBoxLayout()
        brow.addWidget(self.barcode, 1)
        brow.addWidget(gen)
        self.sku = QLineEdit(p.get("sku", ""))
        self.cost = self._money(p.get("purchase_price", 0))
        self.price = self._money(p.get("selling_price", 0))
        self.qty = QSpinBox()
        self.qty.setRange(0, 10_000_000)
        self.qty.setValue(int(p.get("quantity", 0)))
        self.low = QSpinBox()
        self.low.setRange(0, 1_000_000)
        self.low.setValue(int(p.get("low_stock_level", 5)))
        self.cat = QComboBox()
        self.cat.addItem("— None —", None)
        for c in db.list_categories():
            self.cat.addItem(c["name"], c["id"])
        i = self.cat.findData(p.get("category_id"))
        self.cat.setCurrentIndex(max(i, 0))
        form.addRow("Product name *", self.name)
        form.addRow("Barcode number", brow)
        form.addRow("", self.scan_note)
        form.addRow("SKU", self.sku)
        form.addRow("Purchase price", self.cost)
        form.addRow("Selling price *", self.price)
        form.addRow("Quantity in stock", self.qty)
        form.addRow("Low-stock alert at", self.low)
        form.addRow("Category", self.cat)
        lay.addLayout(form)
        irow = QHBoxLayout()
        self.preview = QLabel()
        self.preview.setFixedSize(72, 72)
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setObjectName("Card")
        irow.addWidget(self.preview)
        irow.addWidget(button("Choose image…", slot=self.pick_image))
        irow.addWidget(button("Remove image", slot=self.clear_image))
        irow.addStretch()
        lay.addLayout(irow)
        self.show_image()
        brow2 = QHBoxLayout()
        brow2.addStretch()
        brow2.addWidget(button("Cancel", slot=self.reject))
        brow2.addWidget(button("Save product", "primary", self.save))
        lay.addLayout(brow2)

    def on_phone_scan(self, code):
        """Called by the main window when a phone scans while this form is open."""
        self.barcode.setText(code)
        used = db.find_product(code)
        if used and (not self.product or used["id"] != self.product["id"]):
            self.scan_note.setObjectName("Warn")
            self.scan_note.setText(f"⚠ Barcode {code} is already used by '{used['name']}'.")
        else:
            self.scan_note.setObjectName("Good")
            self.scan_note.setText(f"✔ Barcode {code} filled from phone scanner.")
        self.scan_note.style().unpolish(self.scan_note)
        self.scan_note.style().polish(self.scan_note)
        if not self.name.text().strip():
            self.name.setFocus()
        return "Filled into product form"

    def _release_sink(self, *_):
        if scanner_hub.scan_sink == self.on_phone_scan:
            scanner_hub.scan_sink = None

    @staticmethod
    def _money(v):
        s = QDoubleSpinBox()
        s.setRange(0, 1e9)
        s.setDecimals(2)
        s.setGroupSeparatorShown(True)
        s.setValue(float(v or 0))
        return s

    def show_image(self):
        pm = QPixmap(self.image_path) if self.image_path and os.path.exists(self.image_path) else QPixmap()
        if pm.isNull():
            self.preview.setText("No image")
        else:
            self.preview.setPixmap(pm.scaled(68, 68, Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def pick_image(self):
        path, _ = QFileDialog.getOpenFileName(self, "Choose product image", "",
                                              "Images (*.png *.jpg *.jpeg *.bmp *.webp)")
        if not path:
            return
        try:
            dest = os.path.join(db.IMG_DIR, f"p{int(time.time() * 1000)}{os.path.splitext(path)[1].lower()}")
            shutil.copyfile(path, dest)
            self.image_path = dest
            self.show_image()
        except OSError as e:
            error(self, f"Could not copy the image:\n{e}")

    def clear_image(self):
        self.image_path = ""
        self.show_image()

    def save(self):
        data = {"name": self.name.text(), "barcode": self.barcode.text(), "sku": self.sku.text(),
                "purchase_price": self.cost.value(), "selling_price": self.price.value(),
                "quantity": self.qty.value(), "low_stock_level": self.low.value(),
                "category_id": self.cat.currentData(), "image_path": self.image_path}
        try:
            db.save_product(data, self.product["id"] if self.product else None)
        except ValueError as e:
            warn(self, str(e))
            return
        self.accept()


class CategoryDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Categories")
        self.setMinimumSize(360, 380)
        lay = QVBoxLayout(self)
        self.list = QListWidget()
        lay.addWidget(self.list, 1)
        row = QHBoxLayout()
        row.addWidget(button("Add", "primary", self.add))
        row.addWidget(button("Rename", slot=self.rename))
        row.addWidget(button("Delete", "danger", self.delete))
        row.addStretch()
        row.addWidget(button("Close", slot=self.accept))
        lay.addLayout(row)
        self.reload()

    def reload(self):
        self.list.clear()
        for c in db.list_categories():
            it = QListWidgetItem(c["name"])
            it.setData(Qt.UserRole, c["id"])
            self.list.addItem(it)

    def add(self):
        name, ok = QInputDialog.getText(self, "New category", "Category name:")
        if ok:
            try:
                db.add_category(name)
            except ValueError as e:
                warn(self, str(e))
            self.reload()

    def rename(self):
        it = self.list.currentItem()
        if not it:
            return
        name, ok = QInputDialog.getText(self, "Rename category", "New name:", text=it.text())
        if ok:
            try:
                db.rename_category(it.data(Qt.UserRole), name)
            except ValueError as e:
                warn(self, str(e))
            self.reload()

    def delete(self):
        it = self.list.currentItem()
        if it and confirm(self, f"Delete category '{it.text()}'? Products keep existing but become uncategorised."):
            db.delete_category(it.data(Qt.UserRole))
            self.reload()


class ProductsPage(QWidget):
    changed = Signal()

    def __init__(self):
        super().__init__()
        self.setObjectName("Page")
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        top = QHBoxLayout()
        top.addWidget(label("Products", "H1"))
        top.addStretch()
        top.addWidget(button("Categories", slot=self.categories))
        top.addWidget(button("Edit", slot=self.edit))
        top.addWidget(button("Delete", "danger", self.delete))
        top.addWidget(button("＋ Add product", "primary", self.add))
        root.addLayout(top)
        frow = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search by name, barcode or SKU…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.refresh)
        self.cat_filter = QComboBox()
        self.cat_filter.currentIndexChanged.connect(self.refresh)
        frow.addWidget(self.search, 1)
        frow.addWidget(self.cat_filter)
        root.addLayout(frow)
        self.table = make_table(["Product", "Barcode", "SKU", "Category", "Cost", "Price", "Stock"], 0)
        self.table.setIconSize(QSize(34, 34))
        self.table.verticalHeader().setDefaultSectionSize(46)
        self.table.doubleClicked.connect(lambda *_: self.edit())
        root.addWidget(self.table, 1)
        self.count = label("", "Sub")
        root.addWidget(self.count)
        QShortcut(QKeySequence("Ctrl+N"), self, activated=self.add)
        QShortcut(QKeySequence("Ctrl+F"), self, activated=self.search.setFocus)
        self._load_categories()
        self.refresh()

    def _load_categories(self):
        cur = self.cat_filter.currentData()
        self.cat_filter.blockSignals(True)
        self.cat_filter.clear()
        self.cat_filter.addItem("All categories", None)
        for c in db.list_categories():
            self.cat_filter.addItem(c["name"], c["id"])
        self.cat_filter.setCurrentIndex(max(self.cat_filter.findData(cur), 0))
        self.cat_filter.blockSignals(False)

    def refresh(self, *_):
        rows = db.list_products(self.search.text(), self.cat_filter.currentData())
        t = self.table
        t.setRowCount(len(rows))
        for r, p in enumerate(rows):
            name = cell(p["name"], data=p["id"], bold=True)
            if p["image_path"] and os.path.exists(p["image_path"]):
                name.setIcon(QIcon(QPixmap(p["image_path"]).scaled(
                    34, 34, Qt.KeepAspectRatio, Qt.SmoothTransformation)))
            t.setItem(r, 0, name)
            t.setItem(r, 1, cell(p["barcode"] or ""))
            t.setItem(r, 2, cell(p["sku"] or ""))
            t.setItem(r, 3, cell(p["category"] or ""))
            t.setItem(r, 4, cell(money(p["purchase_price"]), right=True))
            t.setItem(r, 5, cell(money(p["selling_price"]), right=True))
            low = p["quantity"] <= p["low_stock_level"]
            t.setItem(r, 6, cell(p["quantity"], right=True, color="#D13438" if low else None, bold=low))
        self.count.setText(f"{len(rows)} product(s)")

    def categories(self):
        CategoryDialog(self).exec()
        self._load_categories()
        self.refresh()
        self.changed.emit()

    def add(self):
        if ProductDialog(self).exec():
            self.refresh()
            self.changed.emit()

    def edit(self):
        pid = selected_data(self.table)
        if pid is None:
            warn(self, "Select a product first.")
            return
        p = db.get_product(pid)
        if p and ProductDialog(self, p).exec():
            self.refresh()
            self.changed.emit()

    def delete(self):
        pid = selected_data(self.table)
        if pid is None:
            warn(self, "Select a product first.")
            return
        p = db.get_product(pid)
        if p and confirm(self, f"Delete '{p['name']}'?\nPast sales keep their records."):
            db.delete_product(pid)
            self.refresh()
            self.changed.emit()

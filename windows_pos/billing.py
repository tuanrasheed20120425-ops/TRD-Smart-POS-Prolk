"""Billing / checkout screen - built for the keyboard.

Typical fast sale (hands never leave the keyboard / scanner):
    scan items  ->  Enter on the empty box  ->  (type cash, or leave exact)  ->  Enter  ->  done.
"""
import math
import re
from datetime import datetime

from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (QComboBox, QDialog, QDoubleSpinBox, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QVBoxLayout, QWidget)

import database as db
import printing
from ui_common import button, card, cell, confirm, label, make_table, money, warn

QTY_RE = re.compile(r"^(\d{1,3})\s*[*xX]\s*(.+)$")        # "3*4792001234567" -> 3 pieces
NOTES = (500, 1000, 2000, 5000)

HINT = ("<b>F2</b> scan box · <b>Enter</b> on empty box → cash · <b>Enter</b> in cash → complete · "
        "<b>F8</b> exact · <b>F9</b> complete · <b>F3</b> hold · <b>F7</b> recall · <b>F10</b> reprint · "
        "<b>F12</b> clear · <b>↑↓ + − Del</b> edit cart · <b>3*code</b> = quantity · <b>F1</b> help")


class HeldDialog(QDialog):
    """List of bills put on hold. Enter = recall, Delete = discard."""

    def __init__(self, parent, held):
        super().__init__(parent)
        self.held = held
        self.choice = None
        self.setWindowTitle("Held bills")
        self.setMinimumSize(460, 340)
        lay = QVBoxLayout(self)
        lay.addWidget(label("Press Enter to recall, Delete to discard", "Sub"))
        self.list = QListWidget()
        self.list.itemActivated.connect(lambda *_: self.recall())
        lay.addWidget(self.list, 1)
        row = QHBoxLayout()
        row.addWidget(button("Recall", "primary", self.recall))
        row.addWidget(button("Discard", "danger", self.discard))
        row.addStretch()
        row.addWidget(button("Close", slot=self.reject))
        lay.addLayout(row)
        QShortcut(QKeySequence(Qt.Key_Delete), self.list, activated=self.discard)
        self.reload()

    def reload(self):
        self.list.clear()
        for i, h in enumerate(self.held):
            n = sum(c["qty"] for c in h["items"])
            total = sum(c["price"] * c["qty"] for c in h["items"])
            self.list.addItem(f"#{i + 1}   {h['time']}   -   {n} item(s)   -   {money(total)}")
        if self.held:
            self.list.setCurrentRow(0)
        self.list.setFocus()

    def recall(self):
        r = self.list.currentRow()
        if r >= 0:
            self.choice = r
            self.accept()

    def discard(self):
        r = self.list.currentRow()
        if r >= 0 and confirm(self, "Discard this held bill?"):
            del self.held[r]
            self.reload()


class BillingPage(QWidget):
    sale_done = Signal()

    def __init__(self):
        super().__init__()
        self.setObjectName("Page")
        self.cart = []
        self.held = []
        self.last_sale_id = None
        self._focus_row = None
        root = QHBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(18)

        left = QVBoxLayout()
        left.addWidget(label("Billing", "H1"))
        sc = card()
        sl = QVBoxLayout(sc)
        sl.setContentsMargins(16, 14, 16, 14)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Scan barcode, or type name / SKU and press Enter  (3*code for quantity)")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.on_text)
        self.search.returnPressed.connect(self.on_enter)
        self.search.installEventFilter(self)
        self.results = QListWidget()
        self.results.setMaximumHeight(170)
        self.results.hide()
        self.results.itemClicked.connect(self.result_clicked)
        self.status = label("Ready - scan a product", "Sub")
        sl.addWidget(self.search)
        sl.addWidget(self.results)
        sl.addWidget(self.status)
        left.addWidget(sc)
        self.table = make_table(["Item", "Price", "Quantity", "Total", ""], 0)
        self.table.verticalHeader().setDefaultSectionSize(48)
        self.table.installEventFilter(self)
        left.addWidget(self.table, 1)
        hint = QLabel(HINT)
        hint.setObjectName("Sub")
        hint.setWordWrap(True)
        left.addWidget(hint)

        right = card()
        right.setFixedWidth(360)
        rl = QVBoxLayout(right)
        rl.setContentsMargins(20, 18, 20, 18)
        rl.setSpacing(8)
        rl.addWidget(label("Payment", "H2"))
        self.sub_lbl = self._row(rl, "Subtotal")
        drow = QHBoxLayout()
        drow.addWidget(QLabel("Discount"))
        self.disc = QDoubleSpinBox()
        self.disc.setMaximum(1e9)
        self.disc.setDecimals(2)
        self.disc.valueChanged.connect(self.recompute)
        self.disc_type = QComboBox()
        self.disc_type.addItems(["Amount", "%"])
        self.disc_type.currentIndexChanged.connect(self.recompute)
        drow.addWidget(self.disc, 1)
        drow.addWidget(self.disc_type)
        rl.addLayout(drow)
        self.disc_lbl = self._row(rl, "Discount applied")
        self.tax_lbl = self._row(rl, "Tax")
        rl.addSpacing(6)
        rl.addWidget(label("Grand Total", "Sub"))
        self.total_lbl = label(money(0), "Big")
        rl.addWidget(self.total_lbl)
        rl.addSpacing(6)
        crow = QHBoxLayout()
        crow.addWidget(QLabel("Cash received (F4)"))
        self.cash = QDoubleSpinBox()
        self.cash.setMaximum(1e9)
        self.cash.setDecimals(2)
        self.cash.setGroupSeparatorShown(True)
        self.cash.valueChanged.connect(self.recompute)
        self.cash.lineEdit().returnPressed.connect(self._cash_enter)
        crow.addWidget(self.cash, 1)
        rl.addLayout(crow)
        qrow = QHBoxLayout()
        qrow.setSpacing(4)
        qrow.addWidget(button("Exact", slot=self.exact, tip="F8"))
        for n in NOTES:
            qrow.addWidget(button(f"{n:,}", slot=lambda _=False, d=n: self.quick_cash(d),
                                  tip=f"Round the total up to the next {n:,} note"))
        rl.addLayout(qrow)
        self.change_title = label("Change", "Sub")
        self.change_lbl = label(money(0), "H2")
        rl.addWidget(self.change_title)
        rl.addWidget(self.change_lbl)
        rl.addStretch()
        self.done_btn = button("Complete Sale  (F9)", "primary", self.complete)
        self.done_btn.setMinimumHeight(46)
        rl.addWidget(self.done_btn)
        hrow = QHBoxLayout()
        hrow.addWidget(button("Hold (F3)", slot=self.hold))
        hrow.addWidget(button("Recall (F7)", slot=self.recall))
        hrow.addWidget(button("Clear (F12)", slot=self.clear_cart))
        rl.addLayout(hrow)
        rl.addWidget(button("Reprint last receipt (F10)", slot=self.reprint_last))
        root.addLayout(left, 1)
        root.addWidget(right)

        for key, fn in (("F2", self.focus_input), ("F3", self.hold), ("F4", self.go_cash_only),
                        ("F7", self.recall), ("F8", self.exact), ("F9", self.complete),
                        ("Ctrl+Return", self.complete), ("Ctrl+Enter", self.complete),
                        ("F10", self.reprint_last), ("Shift+F10", lambda: self.reprint_last(True)),
                        ("F12", self.clear_cart_confirm)):
            QShortcut(QKeySequence(key), self, activated=fn)
        self.refresh_cart()

    @staticmethod
    def _row(layout, text):
        row = QHBoxLayout()
        row.addWidget(QLabel(text))
        val = QLabel(money(0))
        val.setAlignment(Qt.AlignRight)
        row.addWidget(val)
        layout.addLayout(row)
        return val

    # ------------------------------------------------------------- keyboard
    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.KeyPress:
            k = ev.key()
            if obj is self.search:
                if k in (Qt.Key_Up, Qt.Key_Down):
                    d = -1 if k == Qt.Key_Up else 1
                    if self.results.isVisible() and self.results.count():
                        r = min(max(self.results.currentRow() + d, 0), self.results.count() - 1)
                        self.results.setCurrentRow(r)
                    else:
                        self.move_selection(d)
                    return True
                if not self.search.text() and self.cart_key(k):
                    return True
            elif obj is self.table and self.cart_key(k):
                return True
        return super().eventFilter(obj, ev)

    def cart_key(self, k):
        """Edit the highlighted cart row with + - Delete."""
        if not self.cart:
            return False
        if k in (Qt.Key_Plus, Qt.Key_Equal):
            self.change_qty(self.current_row(), 1)
        elif k in (Qt.Key_Minus, Qt.Key_Underscore):
            self.change_qty(self.current_row(), -1)
        elif k == Qt.Key_Delete:
            self.remove(self.current_row())
        else:
            return False
        return True

    def current_row(self):
        r = self.table.currentRow()
        return r if 0 <= r < len(self.cart) else len(self.cart) - 1

    def move_selection(self, d):
        if self.cart:
            self.table.selectRow(min(max(self.current_row() + d, 0), len(self.cart) - 1))

    def go_cash(self):
        """Enter on an empty scan box: jump to cash with the exact amount pre-filled."""
        if not self.cart:
            return
        total = self.totals()[3]
        if self.cash.value() + 0.005 < total:
            self.cash.setValue(total)
        self.go_cash_only()

    def go_cash_only(self):
        self.cash.setFocus()
        self.cash.lineEdit().selectAll()

    def _cash_enter(self):
        self.cash.interpretText()
        self.complete()

    # ----------------------------------------------------------------- input
    def focus_input(self):
        self.search.setFocus()
        self.search.selectAll()

    def refresh(self):
        self.recompute()
        self.focus_input()

    def on_text(self, text):
        text = text.strip()
        self.results.clear()
        m = QTY_RE.match(text)
        if m:
            text = m.group(2).strip()
        if not text:
            self.results.hide()
            return
        for p in db.list_products(text)[:8]:
            it = QListWidgetItem(f"{p['name']}   |   {money(p['selling_price'])}   |   stock {p['quantity']}")
            it.setData(Qt.UserRole, p["id"])
            self.results.addItem(it)
        if self.results.count():
            self.results.setCurrentRow(0)
        self.results.setVisible(self.results.count() > 0)

    def on_enter(self):
        text = self.search.text().strip()
        if not text:
            self.go_cash()
            return
        qty = 1
        m = QTY_RE.match(text)
        if m:
            qty, text = int(m.group(1)), m.group(2).strip()
        if qty < 1:
            return
        p = db.find_product(text)
        if p is None and self.results.currentItem() is not None:
            p = db.get_product(self.results.currentItem().data(Qt.UserRole))
        if p is None:
            self.set_status(f"No product found for '{text}'", bad=True)
            return
        ok, _ = self.add_product(p, qty)
        if ok:
            self.search.clear()

    def result_clicked(self, item):
        p = db.get_product(item.data(Qt.UserRole))
        if p and self.add_product(p)[0]:
            self.search.clear()
        self.focus_input()

    def set_status(self, text, bad=False):
        self.status.setObjectName("Warn" if bad else "Sub")
        self.status.setStyleSheet("")
        self.status.style().unpolish(self.status)
        self.status.style().polish(self.status)
        self.status.setText(text)

    # ------------------------------------------------------------------ cart
    def add_product(self, p, qty=1):
        p = db.get_product(p["id"]) or p      # fresh stock level
        in_cart = next((c for c in self.cart if c["id"] == p["id"]), None)
        have = in_cart["qty"] if in_cart else 0
        if p["quantity"] <= 0:
            msg = f"'{p['name']}' is out of stock"
            self.set_status(msg, bad=True)
            return False, msg
        if have + qty > p["quantity"]:
            msg = f"Only {p['quantity']} of '{p['name']}' in stock"
            self.set_status(msg, bad=True)
            return False, msg
        if in_cart:
            in_cart["qty"] += qty
            in_cart["stock"] = p["quantity"]
        else:
            self.cart.append({"id": p["id"], "name": p["name"], "barcode": p["barcode"],
                              "price": p["selling_price"], "qty": qty, "stock": p["quantity"]})
        self._focus_row = next(i for i, c in enumerate(self.cart) if c["id"] == p["id"])
        self.set_status(f"Added: {qty} x {p['name']}" if qty > 1 else f"Added: {p['name']}")
        self.refresh_cart()
        return True, "Added"

    def change_qty(self, i, delta):
        if not 0 <= i < len(self.cart):
            return
        c = self.cart[i]
        new = c["qty"] + delta
        if new <= 0:
            self.remove(i)
            return
        if new > c["stock"]:
            self.set_status(f"Only {c['stock']} of '{c['name']}' in stock", bad=True)
            return
        c["qty"] = new
        self._focus_row = i
        self.refresh_cart()

    def remove(self, i):
        if 0 <= i < len(self.cart):
            del self.cart[i]
            self._focus_row = min(i, len(self.cart) - 1)
            self.refresh_cart()

    def clear_cart(self):
        self.cart.clear()
        self.disc.setValue(0)
        self.cash.setValue(0)
        self._focus_row = None
        self.refresh_cart()
        self.focus_input()

    def clear_cart_confirm(self):
        if self.cart and not confirm(self, "Clear the whole cart?"):
            return
        self.clear_cart()

    def refresh_cart(self):
        t = self.table
        t.setRowCount(len(self.cart))
        for i, c in enumerate(self.cart):
            t.setItem(i, 0, cell(c["name"], bold=True))
            t.setItem(i, 1, cell(money(c["price"]), right=True))
            t.setItem(i, 3, cell(money(c["price"] * c["qty"]), right=True, bold=True))
            w = QWidget()
            h = QHBoxLayout(w)
            h.setContentsMargins(4, 4, 4, 4)
            minus = button("−", "small", lambda _=False, k=i: self.change_qty(k, -1))
            plus = button("+", "small", lambda _=False, k=i: self.change_qty(k, 1))
            minus.setFocusPolicy(Qt.NoFocus)
            plus.setFocusPolicy(Qt.NoFocus)
            q = QLabel(str(c["qty"]))
            q.setAlignment(Qt.AlignCenter)
            q.setMinimumWidth(32)
            h.addWidget(minus)
            h.addWidget(q)
            h.addWidget(plus)
            t.setCellWidget(i, 2, w)
            wx = QWidget()
            hx = QHBoxLayout(wx)
            hx.setContentsMargins(4, 4, 4, 4)
            rm = button("✕", "danger", lambda _=False, k=i: self.remove(k), "Remove")
            rm.setFocusPolicy(Qt.NoFocus)
            hx.addWidget(rm)
            t.setCellWidget(i, 4, wx)
        if self.cart:
            row = self._focus_row if self._focus_row is not None else len(self.cart) - 1
            t.selectRow(min(max(row, 0), len(self.cart) - 1))
            t.scrollToItem(t.item(t.currentRow(), 0))
        self.recompute()

    # ---------------------------------------------------------------- totals
    def subtotal(self):
        return round(sum(c["price"] * c["qty"] for c in self.cart), 2)

    def discount_amount(self):
        sub = self.subtotal()
        v = self.disc.value()
        amt = sub * v / 100.0 if self.disc_type.currentIndex() == 1 else v
        return round(min(max(amt, 0), sub), 2)

    def totals(self):
        sub, disc = self.subtotal(), self.discount_amount()
        tax, total = db.calc_totals(sub, disc)
        return sub, disc, tax, total

    def recompute(self):
        sub, disc, tax, total = self.totals()
        self.sub_lbl.setText(money(sub))
        self.disc_lbl.setText("- " + money(disc))
        self.tax_lbl.setText(money(tax))
        self.total_lbl.setText(money(total))
        paid = self.cash.value()
        diff = round(paid - total, 2)
        if diff >= 0:
            self.change_title.setText("Change")
            self.change_lbl.setText(money(diff))
            self.change_lbl.setObjectName("Good")
        else:
            self.change_title.setText("Balance due")
            self.change_lbl.setText(money(-diff))
            self.change_lbl.setObjectName("Warn")
        self.change_lbl.style().unpolish(self.change_lbl)
        self.change_lbl.style().polish(self.change_lbl)
        self.done_btn.setEnabled(bool(self.cart))

    def exact(self):
        self.cash.setValue(self.totals()[3])

    def quick_cash(self, denom):
        total = self.totals()[3]
        self.cash.setValue(max(math.ceil(total / denom), 1) * denom)

    # ----------------------------------------------------------- hold/recall
    def hold(self):
        if not self.cart:
            self.set_status("Nothing to hold - the cart is empty", bad=True)
            return
        self.held.append({"time": datetime.now().strftime("%H:%M"), "items": [dict(c) for c in self.cart],
                          "disc": self.disc.value(), "dtype": self.disc_type.currentIndex()})
        self.clear_cart()
        self.set_status(f"Bill put on hold ({len(self.held)} waiting) - press F7 to recall")

    def recall(self):
        if not self.held:
            self.set_status("No held bills", bad=True)
            return
        dlg = HeldDialog(self, self.held)
        if dlg.exec() and dlg.choice is not None:
            bill = self.held.pop(dlg.choice)
            for it in bill["items"]:
                p = db.get_product(it["id"])
                if p:
                    self.add_product(p, it["qty"])
            self.disc_type.setCurrentIndex(bill["dtype"])
            self.disc.setValue(bill["disc"])
            self.set_status("Held bill recalled")
        self.focus_input()

    # -------------------------------------------------------------- checkout
    def complete(self):
        if not self.cart:
            self.set_status("Cart is empty - scan a product first", bad=True)
            return
        sub, disc, tax, total = self.totals()
        if self.cash.value() + 0.005 < total:
            warn(self, "Cash received is less than the grand total.")
            self.go_cash_only()
            return
        items = [{"product_id": c["id"], "name": c["name"], "qty": c["qty"], "price": c["price"]}
                 for c in self.cart]
        try:
            sale_id = db.create_sale(items, disc, self.cash.value())
        except ValueError as e:
            warn(self, str(e), "Sale not completed")
            self.refresh_cart()
            return
        except Exception as e:  # noqa: BLE001
            warn(self, f"Unexpected database error:\n{e}", "Sale not completed")
            return
        self.last_sale_id = sale_id
        self.clear_cart()
        self.sale_done.emit()
        printing.after_sale(self, sale_id)
        self.focus_input()

    def reprint_last(self, preview=False):
        if not self.last_sale_id:
            self.set_status("No sale yet in this session - use Reports > Invoices to reprint", bad=True)
            return
        (printing.preview if preview is True else printing.print_receipt)(self, self.last_sale_id)

    # ------------------------------------------------------- phone scanning
    def add_scanned(self, code, device_name="", qty=1):
        """Called when a phone sends a barcode. Returns the reply for the phone."""
        qty = max(1, min(int(qty or 1), 999))
        p = db.find_product(code)
        if p is None:
            self.set_status(f"{device_name}: unknown barcode {code}", bad=True)
            return {"type": "result", "barcode": code, "found": False, "message": "Product not found"}
        ok, msg = self.add_product(p, qty)
        in_cart = next((c["qty"] for c in self.cart if c["id"] == p["id"]), 0)
        if ok:
            self.set_status(f"{device_name}: added {qty} x {p['name']}")
        return {"type": "result", "barcode": code, "found": True, "added": ok, "name": p["name"],
                "price": p["selling_price"], "cart_qty": in_cart, "message": "Added" if ok else msg}

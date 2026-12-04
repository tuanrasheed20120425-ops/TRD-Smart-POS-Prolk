"""Sales, profit and product reports with PDF / CSV export."""
import csv
import html
from datetime import date, datetime, timedelta

from PySide6.QtCore import QDate
from PySide6.QtWidgets import (QComboBox, QDateEdit, QFileDialog, QHBoxLayout, QVBoxLayout, QWidget)

import database as db
import printing
from ui_common import (StatCard, button, cell, error, fill_table, info, label, make_table, money,
                       selected_data, warn)

TYPES = ["Sales by day", "Profit by day", "Product sales", "Invoices"]
PERIODS = ["Today", "This week", "This month", "Custom range"]


class ReportsPage(QWidget):
    def __init__(self):
        super().__init__()
        self.setObjectName("Page")
        self.headers, self.rows, self.right_cols = [], [], ()
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(12)
        top = QHBoxLayout()
        top.addWidget(label("Reports", "H1"))
        top.addStretch()
        self.reprint_btn = button("Reprint invoice", slot=self.reprint)
        top.addWidget(self.reprint_btn)
        top.addWidget(button("Export CSV", slot=self.export_csv))
        top.addWidget(button("Export PDF", "primary", self.export_pdf))
        root.addLayout(top)

        f = QHBoxLayout()
        self.type = QComboBox()
        self.type.addItems(TYPES)
        self.period = QComboBox()
        self.period.addItems(PERIODS)
        self.d_from = QDateEdit(QDate.currentDate().addDays(-30))
        self.d_to = QDateEdit(QDate.currentDate())
        for d in (self.d_from, self.d_to):
            d.setCalendarPopup(True)
            d.setDisplayFormat("yyyy-MM-dd")
            d.dateChanged.connect(self.refresh)
        self.type.currentIndexChanged.connect(self.refresh)
        self.period.currentIndexChanged.connect(self._period_changed)
        f.addWidget(label("Report"))
        f.addWidget(self.type)
        f.addWidget(label("Period"))
        f.addWidget(self.period)
        f.addWidget(label("From"))
        f.addWidget(self.d_from)
        f.addWidget(label("To"))
        f.addWidget(self.d_to)
        f.addStretch()
        root.addLayout(f)

        cards = QHBoxLayout()
        self.c_sales = StatCard("Sales")
        self.c_orders = StatCard("Orders")
        self.c_items = StatCard("Items sold")
        self.c_profit = StatCard("Profit", "#107C10")
        for c in (self.c_sales, self.c_orders, self.c_items, self.c_profit):
            cards.addWidget(c)
        root.addLayout(cards)
        self.table = make_table(["-"], 0)
        root.addWidget(self.table, 1)
        self._period_changed()

    def date_range(self):
        t = date.today()
        p = self.period.currentText()
        if p == "Today":
            return t, t
        if p == "This week":
            return t - timedelta(days=t.weekday()), t
        if p == "This month":
            return t.replace(day=1), t
        a, b = self.d_from.date().toPython(), self.d_to.date().toPython()
        return (a, b) if a <= b else (b, a)

    def _period_changed(self, *_):
        custom = self.period.currentText() == "Custom range"
        self.d_from.setEnabled(custom)
        self.d_to.setEnabled(custom)
        self.refresh()

    def _set(self, headers, rows, right_cols, data=None):
        self.headers, self.rows, self.right_cols = headers, rows, right_cols
        t = self.table
        t.setColumnCount(len(headers))
        t.setHorizontalHeaderLabels(headers)
        fill_table(t, rows, right_cols, data)

    def refresh(self, *_):
        a, b = self.date_range()
        sa, sb = a.isoformat(), b.isoformat()
        s = db.summary(sa, sb)
        self.c_sales.set(money(s["total"]), f"{sa} → {sb}")
        self.c_orders.set(s["orders"])
        self.c_items.set(s["items"])
        self.c_profit.set(money(s["profit"]), "Sales minus tax, discounts and cost")
        kind = self.type.currentText()
        self.reprint_btn.setVisible(kind == "Invoices")
        if kind == "Sales by day":
            rows = [[r["day"], r["orders"], money(r["subtotal"]), money(r["discount"]), money(r["tax"]),
                     money(r["total"])] for r in db.sales_by_day(sa, sb)]
            self._set(["Date", "Orders", "Subtotal", "Discount", "Tax", "Total"], rows, (1, 2, 3, 4, 5))
        elif kind == "Profit by day":
            rows = []
            for r in db.sales_by_day(sa, sb):
                net = (r["subtotal"] or 0) - (r["discount"] or 0)
                margin = (r["profit"] / net * 100) if net else 0
                rows.append([r["day"], r["orders"], money(net), money(net - (r["profit"] or 0)),
                             money(r["profit"]), f"{margin:.1f}%"])
            self._set(["Date", "Orders", "Net sales", "Cost of goods", "Profit", "Margin"], rows, (1, 2, 3, 4, 5))
        elif kind == "Product sales":
            rows = [[r["name"], r["barcode"], r["qty"], money(r["revenue"]), money(r["cost"]),
                     money(r["profit"])] for r in db.product_sales(sa, sb)]
            self._set(["Product", "Barcode", "Qty sold", "Revenue", "Cost", "Gross profit"], rows, (2, 3, 4, 5))
        else:
            sales = db.list_sales(sa, sb)
            rows = [[r["invoice_no"], r["created_at"], r["items"], money(r["subtotal"]), money(r["discount"]),
                     money(r["tax"]), money(r["total"])] for r in sales]
            self._set(["Invoice", "Date & time", "Items", "Subtotal", "Discount", "Tax", "Total"], rows,
                      (2, 3, 4, 5, 6), [r["id"] for r in sales])

    def reprint(self):
        sid = selected_data(self.table)
        if not sid:
            warn(self, "Select an invoice first.")
            return
        sale, _ = db.get_sale(sid)
        printing.receipt_dialog(self, sid, "Receipt", f"{sale['invoice_no']}  -  {money(sale['total'])}")

    # ---------------------------------------------------------------- export
    def _default_name(self, ext):
        a, b = self.date_range()
        return f"{self.type.currentText().replace(' ', '_')}_{a}_{b}.{ext}"

    def export_csv(self):
        if not self.rows:
            warn(self, "There is no data to export for this period.")
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export CSV", self._default_name("csv"), "CSV (*.csv)")
        if not path:
            return
        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as f:
                w = csv.writer(f)
                w.writerow(self.headers)
                w.writerows(self.rows)
        except OSError as e:
            error(self, f"Could not save the file:\n{e}")
            return
        info(self, f"Saved:\n{path}")

    def export_pdf(self):
        if not self.rows:
            warn(self, "There is no data to export for this period.")
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export PDF", self._default_name("pdf"), "PDF (*.pdf)")
        if not path:
            return
        a, b = self.date_range()
        e = html.escape
        head = "".join(f"<th bgcolor='#E8F0FA' align='{'right' if i in self.right_cols else 'left'}'>{e(h)}</th>"
                       for i, h in enumerate(self.headers))
        body = "".join("<tr>" + "".join(
            f"<td align='{'right' if i in self.right_cols else 'left'}'>{e(str(v))}</td>"
            for i, v in enumerate(row)) + "</tr>" for row in self.rows)
        s = db.summary(a.isoformat(), b.isoformat())
        doc = (f"<h2>{e(db.get_setting('business_name'))}</h2><h3>{e(self.type.currentText())}</h3>"
               f"<p>Period: {a} to {b}<br>Sales: <b>{money(s['total'])}</b> &nbsp; Orders: <b>{s['orders']}</b> "
               f"&nbsp; Profit: <b>{money(s['profit'])}</b><br>Generated {datetime.now():%Y-%m-%d %H:%M} "
               f"by {db.APP_NAME}</p><table width='100%' border='1' cellspacing='0' cellpadding='5' "
               f"style='border-collapse:collapse'><tr>{head}</tr>{body}</table>")
        try:
            printing.html_to_pdf(path, doc)
        except Exception as ex:  # noqa: BLE001
            error(self, f"Could not create the PDF:\n{ex}")
            return
        info(self, f"Saved:\n{path}")

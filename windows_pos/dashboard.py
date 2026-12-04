"""Dashboard: key numbers, 7-day sales chart and recent transactions."""
from PySide6.QtCharts import QBarCategoryAxis, QBarSeries, QBarSet, QChart, QChartView, QValueAxis
from PySide6.QtCore import QMargins, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QVBoxLayout, QWidget

import database as db
import printing
import ui_common as ui
from ui_common import StatCard, card, cell, label, make_table, money


class DashboardPage(QWidget):
    def __init__(self):
        super().__init__()
        self.setObjectName("Page")
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)
        root.addWidget(label("Dashboard", "H1"))
        grid = QGridLayout()
        grid.setSpacing(14)
        self.c_sales = StatCard("Total Sales")
        self.c_orders = StatCard("Today's Orders")
        self.c_products = StatCard("Total Products")
        self.c_low = StatCard("Low Stock Alerts")
        for i, c in enumerate((self.c_sales, self.c_orders, self.c_products, self.c_low)):
            grid.addWidget(c, 0, i)
        root.addLayout(grid)

        row = QHBoxLayout()
        row.setSpacing(14)
        chart_card = card()
        cl = QVBoxLayout(chart_card)
        cl.setContentsMargins(16, 14, 16, 14)
        cl.addWidget(label("Sales overview - last 7 days", "H2"))
        self.view = QChartView()
        self.view.setRenderHint(QPainter.Antialiasing)
        self.view.setStyleSheet("background: transparent; border: none;")
        self.view.setMinimumHeight(240)
        cl.addWidget(self.view)
        row.addWidget(chart_card, 3)

        rec = card()
        rl = QVBoxLayout(rec)
        rl.setContentsMargins(16, 14, 16, 14)
        rl.addWidget(label("Recent transactions", "H2"))
        rl.addWidget(label("Double-click a row to reprint", "Sub"))
        self.table = make_table(["Invoice", "Time", "Items", "Total"], 0)
        self.table.doubleClicked.connect(self.reprint)
        rl.addWidget(self.table)
        row.addWidget(rec, 4)
        root.addLayout(row, 1)

    def refresh(self):
        s = db.dashboard_stats()
        self.c_sales.set(money(s["total_sales"]), "All time")
        self.c_orders.set(s["orders_today"], f"{money(s['sales_today'])} today")
        self.c_products.set(s["products"], "In catalogue")
        self.c_low.set(s["low_stock"], "At or below alert level")
        self.c_low.value.setStyleSheet("color:#D13438;" if s["low_stock"] else "")
        self.build_chart(s["chart"])
        t = self.table
        t.setRowCount(len(s["recent"]))
        for r, x in enumerate(s["recent"]):
            t.setItem(r, 0, cell(x["invoice_no"], data=x["id"], bold=True))
            t.setItem(r, 1, cell(x["created_at"][5:16]))
            t.setItem(r, 2, cell(x["items"], right=True))
            t.setItem(r, 3, cell(money(x["total"]), right=True))

    def build_chart(self, data):
        ch = QChart()
        ch.setBackgroundVisible(False)
        ch.legend().hide()
        ch.setMargins(QMargins(0, 0, 0, 0))
        bars = QBarSet("Sales")
        bars.append([float(v) for _, v in data])
        bars.setColor(QColor(ui.accent_color()))
        series = QBarSeries()
        series.append(bars)
        series.setBarWidth(0.55)
        ch.addSeries(series)
        text = QColor("#E8EAED" if ui.is_dark() else "#374151")
        grid = QColor("#39404A" if ui.is_dark() else "#E5E7EB")
        ax = QBarCategoryAxis()
        ax.append([d for d, _ in data])
        ax.setLabelsColor(text)
        ax.setGridLineVisible(False)
        ch.addAxis(ax, Qt.AlignBottom)
        series.attachAxis(ax)
        ay = QValueAxis()
        ay.setRange(0, max(max(float(v) for _, v in data), 1.0) * 1.15)
        ay.setLabelFormat("%.0f")
        ay.setLabelsColor(text)
        ay.setGridLineColor(grid)
        ch.addAxis(ay, Qt.AlignLeft)
        series.attachAxis(ay)
        self.view.setChart(ch)

    def reprint(self, *_):
        sid = ui.selected_data(self.table)
        if sid:
            sale, _ = db.get_sale(sid)
            printing.receipt_dialog(self, sid, "Receipt", f"{sale['invoice_no']}  -  {money(sale['total'])}")

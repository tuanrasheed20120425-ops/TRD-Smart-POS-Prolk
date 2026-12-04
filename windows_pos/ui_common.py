"""Shared look & feel: Windows 11 style light/dark themes and small widget helpers."""
import os
import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QFrame, QHeaderView, QLabel, QMessageBox, QPushButton,
                               QTableWidget, QTableWidgetItem, QVBoxLayout)

import database as db

ACCENTS = {"Blue": "#0067C0", "Teal": "#0F8B8D", "Purple": "#6D4AFF",
           "Green": "#2E8B57", "Orange": "#D9622B"}

_state = {"symbol": "Rs.", "dark": False, "accent": ACCENTS["Blue"]}


def resource_path(rel):
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, rel)


def money(v):
    return f"{_state['symbol']} {float(v or 0):,.2f}"


def is_dark():
    return _state["dark"]


def accent_color():
    return _state["accent"]


def _mix(c1, c2, t):
    a, b = QColor(c1), QColor(c2)
    return QColor(int(a.red() * (1 - t) + b.red() * t), int(a.green() * (1 - t) + b.green() * t),
                  int(a.blue() * (1 - t) + b.blue() * t)).name()


QSS = """
* { font-family: "Segoe UI", "Inter", "Noto Sans", Arial; font-size: 10pt; color: @TEXT; }
QMainWindow, QDialog, QWidget#Page { background: @BG; }
QLabel { background: transparent; }
QLabel#H1 { font-size: 20pt; font-weight: 600; }
QLabel#H2 { font-size: 12pt; font-weight: 600; }
QLabel#Sub { color: @SUB; }
QLabel#StatValue { font-size: 19pt; font-weight: 700; }
QLabel#Big { font-size: 22pt; font-weight: 700; color: @ACCENT; }
QLabel#Warn { color: #D13438; font-weight: 600; }
QLabel#Good { color: #107C10; font-weight: 600; }
QFrame#Card { background: @CARD; border: 1px solid @BORDER; border-radius: 12px; }
QFrame#Sidebar { background: @SIDE; border-right: 1px solid @BORDER; }
QPushButton { background: @CARD; border: 1px solid @BORDER; border-radius: 8px; padding: 7px 16px; }
QPushButton:hover { background: @HOVER; }
QPushButton:disabled { color: @SUB; background: @ALT; }
QPushButton[kind="primary"] { background: @ACCENT; border: 1px solid @ACCENT; color: white; font-weight: 600; }
QPushButton[kind="primary"]:hover { background: @ACCENTD; }
QPushButton[kind="primary"]:disabled { background: @BORDER; border-color: @BORDER; color: @SUB; }
QPushButton[kind="danger"] { color: #D13438; border: 1px solid #D13438; }
QPushButton[kind="small"] { padding: 2px 8px; min-width: 24px; font-weight: 700; }
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QDateEdit, QTextEdit, QPlainTextEdit {
    background: @CARD; border: 1px solid @BORDER; border-radius: 8px; padding: 6px 10px;
    selection-background-color: @ACCENT; selection-color: white; }
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus, QDateEdit:focus,
QTextEdit:focus { border: 1px solid @ACCENT; }
QComboBox::drop-down { border: none; width: 24px; }
QComboBox QAbstractItemView { background: @CARD; border: 1px solid @BORDER;
    selection-background-color: @ACCENTL; selection-color: @TEXT; outline: 0; }
QTableWidget { background: @CARD; alternate-background-color: @ALT; border: 1px solid @BORDER;
    border-radius: 10px; gridline-color: transparent; selection-background-color: @ACCENTL;
    selection-color: @TEXT; outline: 0; }
QTableWidget::item { padding: 4px 8px; }
QHeaderView::section { background: @ALT; border: none; border-bottom: 1px solid @BORDER;
    padding: 8px; font-weight: 600; color: @SUB; }
QListWidget { background: @CARD; border: 1px solid @BORDER; border-radius: 10px; outline: 0; }
QListWidget::item { padding: 8px 10px; }
QListWidget::item:selected { background: @ACCENTL; color: @TEXT; }
QListWidget#Nav { background: transparent; border: none; }
QListWidget#Nav::item { padding: 11px 14px; margin: 2px 10px; border-radius: 8px; }
QListWidget#Nav::item:hover { background: @HOVER; }
QListWidget#Nav::item:selected { background: @ACCENTL; color: @ACCENT; font-weight: 600; }
QTabWidget::pane { border: 1px solid @BORDER; border-radius: 10px; background: @CARD; top: -1px; }
QTabBar::tab { padding: 9px 20px; border: none; color: @SUB; background: transparent; }
QTabBar::tab:selected { color: @ACCENT; border-bottom: 2px solid @ACCENT; font-weight: 600; }
QGroupBox { background: @CARD; border: 1px solid @BORDER; border-radius: 12px; margin-top: 16px;
    padding: 16px 14px 10px 14px; font-weight: 600; }
QGroupBox::title { subcontrol-origin: margin; left: 14px; padding: 0 6px; color: @ACCENT; }
QCheckBox { spacing: 8px; background: transparent; }
QScrollArea { border: none; background: transparent; }
QScrollBar:vertical { width: 10px; background: transparent; margin: 2px; }
QScrollBar::handle:vertical { background: @BORDER; border-radius: 5px; min-height: 30px; }
QScrollBar:horizontal { height: 10px; background: transparent; margin: 2px; }
QScrollBar::handle:horizontal { background: @BORDER; border-radius: 5px; min-width: 30px; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QStatusBar { background: @SIDE; border-top: 1px solid @BORDER; }
QToolTip { background: @CARD; color: @TEXT; border: 1px solid @BORDER; padding: 4px; }
QMessageBox { background: @BG; }
"""


def build_stylesheet(accent, dark):
    if dark:
        pal = dict(BG="#1B1F24", CARD="#262B32", TEXT="#E8EAED", SUB="#98A2B3", BORDER="#39404A",
                   HOVER="#313843", SIDE="#21262C", ALT="#2B313A")
        light = _mix(accent, "#262B32", 0.72)
    else:
        pal = dict(BG="#F5F7FA", CARD="#FFFFFF", TEXT="#1B1F24", SUB="#6B7280", BORDER="#E2E6EC",
                   HOVER="#EEF3FA", SIDE="#FFFFFF", ALT="#F8FAFC")
        light = _mix(accent, "#FFFFFF", 0.88)
    pal.update(ACCENT=accent, ACCENTL=light, ACCENTD=_mix(accent, "#000000", 0.18))
    css = QSS
    for key in sorted(pal, key=len, reverse=True):
        css = css.replace("@" + key, pal[key])
    return css


def apply_theme(app):
    dark = db.get_setting("theme_mode", "light") == "dark"
    accent = ACCENTS.get(db.get_setting("accent", "Blue"), ACCENTS["Blue"])
    _state.update(dark=dark, accent=accent, symbol=db.get_setting("currency_symbol", "Rs.") or "Rs.")
    app.setStyleSheet(build_stylesheet(accent, dark))


def refresh_currency():
    _state["symbol"] = db.get_setting("currency_symbol", "Rs.") or "Rs."


# ------------------------------------------------------------------ widgets
def card():
    f = QFrame()
    f.setObjectName("Card")
    return f


def label(text, name=None):
    lb = QLabel(text)
    if name:
        lb.setObjectName(name)
    return lb


def button(text, kind=None, slot=None, tip=None):
    b = QPushButton(text)
    if kind:
        b.setProperty("kind", kind)
    if slot:
        b.clicked.connect(slot)
    if tip:
        b.setToolTip(tip)
    b.setCursor(Qt.PointingHandCursor)
    return b


def make_table(headers, stretch_col=0):
    t = QTableWidget(0, len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.verticalHeader().setVisible(False)
    t.verticalHeader().setDefaultSectionSize(40)
    t.setEditTriggers(QTableWidget.NoEditTriggers)
    t.setSelectionBehavior(QTableWidget.SelectRows)
    t.setSelectionMode(QTableWidget.SingleSelection)
    t.setAlternatingRowColors(True)
    t.setShowGrid(False)
    h = t.horizontalHeader()
    h.setSectionResizeMode(QHeaderView.ResizeToContents)
    h.setSectionResizeMode(stretch_col, QHeaderView.Stretch)
    h.setHighlightSections(False)
    return t


def cell(text, right=False, data=None, color=None, bold=False):
    it = QTableWidgetItem(str(text))
    if right:
        it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
    else:
        it.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
    if data is not None:
        it.setData(Qt.UserRole, data)
    if color:
        it.setForeground(QColor(color))
    if bold:
        f = it.font()
        f.setBold(True)
        it.setFont(f)
    return it


def fill_table(t, rows, right_cols=(), data_list=None):
    """rows: list of lists of strings."""
    t.setRowCount(0)
    t.setRowCount(len(rows))
    for r, row in enumerate(rows):
        for c, val in enumerate(row):
            t.setItem(r, c, cell(val, right=c in right_cols,
                                 data=data_list[r] if data_list and c == 0 else None))


def selected_data(t):
    r = t.currentRow()
    if r < 0:
        return None
    it = t.item(r, 0)
    return it.data(Qt.UserRole) if it else None


class StatCard(QFrame):
    def __init__(self, title, color=None):
        super().__init__()
        self.setObjectName("Card")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 14, 18, 14)
        lay.setSpacing(2)
        self.title = label(title, "Sub")
        self.value = label("-", "StatValue")
        self.note = label("", "Sub")
        if color:
            self.value.setStyleSheet(f"color:{color};")
        lay.addWidget(self.title)
        lay.addWidget(self.value)
        lay.addWidget(self.note)

    def set(self, value, note=""):
        self.value.setText(str(value))
        self.note.setText(note)


def info(parent, text, title="TRD Smart POS Pro"):
    QMessageBox.information(parent, title, text)


def warn(parent, text, title="Please check"):
    QMessageBox.warning(parent, title, text)


def error(parent, text, title="Error"):
    QMessageBox.critical(parent, title, text)


def confirm(parent, text, title="Please confirm"):
    return QMessageBox.question(parent, title, text, QMessageBox.Yes | QMessageBox.No,
                                QMessageBox.No) == QMessageBox.Yes

"""Application settings: business, tax, receipts, printer, scanner server, theme, backup."""
import os
import shutil
from datetime import datetime

from PySide6.QtCore import Qt, Signal
from PySide6.QtPrintSupport import QPrinterInfo
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout,
                               QGroupBox, QHBoxLayout, QLineEdit, QScrollArea, QSpinBox, QVBoxLayout,
                               QWidget)

import database as db
from ui_common import ACCENTS, button, confirm, error, info, label, warn


class SettingsPage(QWidget):
    saved = Signal()
    data_replaced = Signal()

    def __init__(self):
        super().__init__()
        self.setObjectName("Page")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 20, 24, 20)
        top = QHBoxLayout()
        top.addWidget(label("Settings", "H1"))
        top.addStretch()
        top.addWidget(button("Save settings", "primary", self.save))
        outer.addLayout(top)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        body = QWidget()
        body.setObjectName("Page")
        lay = QVBoxLayout(body)
        lay.setContentsMargins(0, 0, 8, 0)
        scroll.setWidget(body)
        outer.addWidget(scroll, 1)

        # business
        g = QGroupBox("Business information")
        f = QFormLayout(g)
        self.name = QLineEdit()
        self.addr = QLineEdit()
        self.phone = QLineEdit()
        self.email = QLineEdit()
        self.taxno = QLineEdit()
        self.logo = QLineEdit()
        self.logo.setReadOnly(True)
        lrow = QHBoxLayout()
        lrow.addWidget(self.logo, 1)
        lrow.addWidget(button("Browse…", slot=self.pick_logo))
        lrow.addWidget(button("Clear", slot=lambda: self.logo.setText("")))
        f.addRow("Business name", self.name)
        f.addRow("Address", self.addr)
        f.addRow("Phone", self.phone)
        f.addRow("Email", self.email)
        f.addRow("Tax registration no.", self.taxno)
        f.addRow("Logo", lrow)
        lay.addWidget(g)

        # currency + tax
        g = QGroupBox("Currency & tax")
        f = QFormLayout(g)
        cur = QLineEdit("LKR - Sri Lankan Rupee")
        cur.setEnabled(False)
        self.symbol = QLineEdit()
        self.tax_on = QCheckBox("Charge tax on sales")
        self.tax_name = QLineEdit()
        self.tax_rate = QDoubleSpinBox()
        self.tax_rate.setRange(0, 100)
        self.tax_rate.setDecimals(2)
        self.tax_rate.setSuffix(" %")
        f.addRow("Currency", cur)
        f.addRow("Currency symbol", self.symbol)
        f.addRow("", self.tax_on)
        f.addRow("Tax name", self.tax_name)
        f.addRow("Tax rate", self.tax_rate)
        lay.addWidget(g)

        # receipt
        g = QGroupBox("Receipt & printer")
        f = QFormLayout(g)
        self.paper = QComboBox()
        self.paper.addItems(["58mm", "80mm", "A4"])
        self.printer = QComboBox()
        self.printer.addItem("Windows default printer", "")
        for p in QPrinterInfo.availablePrinters():
            self.printer.addItem(p.printerName(), p.printerName())
        self.show_logo = QCheckBox("Print logo on receipt")
        self.footer = QLineEdit()
        self.auto_print = QCheckBox("Print automatically after each sale")
        f.addRow("Paper size", self.paper)
        f.addRow("Printer", self.printer)
        f.addRow("", self.show_logo)
        f.addRow("Footer message", self.footer)
        f.addRow("", self.auto_print)
        lay.addWidget(g)

        # scanner
        g = QGroupBox("Phone scanner server")
        f = QFormLayout(g)
        self.port = QSpinBox()
        self.port.setRange(1024, 65535)
        self.switch = QCheckBox("Jump to Billing screen when a phone scans a barcode")
        f.addRow("Server port", self.port)
        f.addRow("", self.switch)
        f.addRow("", label("Changing the port restarts the server; phones must re-pair "
                           "(scan the QR code again).", "Sub"))
        lay.addWidget(g)

        # theme
        g = QGroupBox("Theme")
        f = QFormLayout(g)
        self.mode = QComboBox()
        self.mode.addItems(["Light", "Dark"])
        self.accent = QComboBox()
        self.accent.addItems(list(ACCENTS))
        f.addRow("Mode", self.mode)
        f.addRow("Accent colour", self.accent)
        lay.addWidget(g)

        # backup
        g = QGroupBox("Database backup & restore")
        v = QVBoxLayout(g)
        v.addWidget(label(f"Database file: {db.DB_PATH}", "Sub"))
        row = QHBoxLayout()
        row.addWidget(button("Back up database…", slot=self.backup))
        row.addWidget(button("Restore from backup…", "danger", self.restore))
        row.addStretch()
        v.addLayout(row)
        lay.addWidget(g)

        lay.addWidget(label(f"{db.APP_NAME} v{db.APP_VERSION}  -  Developed by {db.DEVELOPER}, {db.COMPANY}", "Sub"))
        lay.addStretch()
        self.refresh()

    def refresh(self):
        s = db.all_settings()
        self.name.setText(s.get("business_name", ""))
        self.addr.setText(s.get("business_address", ""))
        self.phone.setText(s.get("business_phone", ""))
        self.email.setText(s.get("business_email", ""))
        self.taxno.setText(s.get("tax_reg_no", ""))
        self.logo.setText(s.get("logo_path", ""))
        self.symbol.setText(s.get("currency_symbol", "Rs."))
        self.tax_on.setChecked(s.get("tax_enabled") == "1")
        self.tax_name.setText(s.get("tax_name", "VAT"))
        self.tax_rate.setValue(float(s.get("tax_rate") or 0))
        self.paper.setCurrentText(s.get("paper_size", "80mm"))
        self.printer.setCurrentIndex(max(self.printer.findData(s.get("printer_name", "")), 0))
        self.show_logo.setChecked(s.get("show_logo") == "1")
        self.footer.setText(s.get("receipt_footer", ""))
        self.auto_print.setChecked(s.get("auto_print") == "1")
        self.port.setValue(int(s.get("server_port") or 8765))
        self.switch.setChecked(s.get("switch_on_scan", "1") == "1")
        self.mode.setCurrentIndex(1 if s.get("theme_mode") == "dark" else 0)
        self.accent.setCurrentText(s.get("accent", "Blue"))

    def pick_logo(self):
        path, _ = QFileDialog.getOpenFileName(self, "Choose logo", "", "Images (*.png *.jpg *.jpeg *.bmp)")
        if not path:
            return
        try:
            dest = os.path.join(db.APP_DIR, "logo" + os.path.splitext(path)[1].lower())
            shutil.copyfile(path, dest)
            self.logo.setText(dest)
        except OSError as e:
            error(self, f"Could not copy the logo:\n{e}")

    def save(self):
        if not self.name.text().strip():
            warn(self, "Business name is required.")
            return
        db.set_settings({
            "business_name": self.name.text().strip(), "business_address": self.addr.text().strip(),
            "business_phone": self.phone.text().strip(), "business_email": self.email.text().strip(),
            "tax_reg_no": self.taxno.text().strip(), "logo_path": self.logo.text(),
            "currency_symbol": self.symbol.text().strip() or "Rs.",
            "tax_enabled": "1" if self.tax_on.isChecked() else "0",
            "tax_name": self.tax_name.text().strip() or "Tax", "tax_rate": self.tax_rate.value(),
            "paper_size": self.paper.currentText(), "printer_name": self.printer.currentData() or "",
            "show_logo": "1" if self.show_logo.isChecked() else "0", "receipt_footer": self.footer.text(),
            "auto_print": "1" if self.auto_print.isChecked() else "0",
            "server_port": self.port.value(),
            "switch_on_scan": "1" if self.switch.isChecked() else "0",
            "theme_mode": "dark" if self.mode.currentIndex() == 1 else "light",
            "accent": self.accent.currentText(),
        })
        self.saved.emit()
        info(self, "Settings saved.")

    def backup(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "Back up database", f"trd_pos_backup_{datetime.now():%Y%m%d_%H%M}.db", "Database (*.db)")
        if not path:
            return
        try:
            db.backup_to(path)
        except Exception as e:  # noqa: BLE001
            error(self, f"Backup failed:\n{e}")
            return
        info(self, f"Backup saved:\n{path}")

    def restore(self):
        path, _ = QFileDialog.getOpenFileName(self, "Restore backup", "", "Database (*.db *.sqlite)")
        if not path:
            return
        if not confirm(self, "This replaces ALL current data with the backup.\n"
                             "(A safety copy of the current data is saved first.)\n\nContinue?"):
            return
        try:
            db.restore_from(path)
        except ValueError as e:
            warn(self, str(e))
            return
        except Exception as e:  # noqa: BLE001
            error(self, f"Restore failed:\n{e}")
            return
        self.refresh()
        self.data_replaced.emit()
        info(self, "Backup restored.")

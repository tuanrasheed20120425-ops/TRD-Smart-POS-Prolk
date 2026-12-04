"""Receipt building, print preview, printing (58mm / 80mm / A4) and PDF export."""
import html
import os

from PySide6.QtCore import QMarginsF, QSizeF, Qt, QUrl
from PySide6.QtGui import QImage, QPageLayout, QPageSize, QPdfWriter, QTextDocument
from PySide6.QtPrintSupport import QPrinter, QPrinterInfo, QPrintPreviewDialog
from PySide6.QtWidgets import QMessageBox

import database as db
from ui_common import money, warn

PAPERS = {"58mm": (58, 7.5), "80mm": (80, 9), "A4": (210, 11)}


def _e(v):
    return html.escape(str(v or ""))


def build_document(sale_id, paper=None):
    paper = paper if paper in PAPERS else db.get_setting("paper_size", "80mm")
    paper = paper if paper in PAPERS else "80mm"
    sale, items = db.get_sale(sale_id)
    if not sale:
        raise ValueError("Sale not found.")
    s = db.all_settings()
    narrow = paper != "A4"
    _, pt = PAPERS[paper]
    doc = QTextDocument()
    doc.setDocumentMargin(4 if narrow else 24)
    font = doc.defaultFont()
    font.setFamily("Arial")
    font.setPointSizeF(pt)
    doc.setDefaultFont(font)

    logo = ""
    path = s.get("logo_path", "")
    if s.get("show_logo") == "1" and path and os.path.exists(path):
        img = QImage(path)
        if not img.isNull():
            img = img.scaledToWidth(90 if narrow else 130, Qt.SmoothTransformation)
            doc.addResource(QTextDocument.ImageResource, QUrl("logo"), img)
            logo = '<p align="center"><img src="logo"></p>'

    head = logo + f'<p align="center"><b style="font-size:{pt + 3}pt">{_e(s.get("business_name"))}</b>'
    for key in ("business_address", "business_phone", "business_email"):
        if s.get(key):
            head += f"<br>{_e(s[key])}"
    if s.get("tax_reg_no"):
        head += f"<br>Tax Reg: {_e(s['tax_reg_no'])}"
    head += "</p>"

    meta = (f"<table width='100%'><tr><td>Invoice: <b>{_e(sale['invoice_no'])}</b></td></tr>"
            f"<tr><td>Date: {_e(sale['created_at'])}</td></tr>"
            f"<tr><td>Cashier: {_e(sale.get('cashier') or 'admin')}</td></tr></table>")

    if narrow:
        rows = "".join(
            f"<tr><td colspan='2'>{_e(i['product_name'])}</td></tr>"
            f"<tr><td>&nbsp;&nbsp;{i['quantity']} x {money(i['unit_price'])}</td>"
            f"<td align='right'>{money(i['line_total'])}</td></tr>" for i in items)
        body = f"<hr><table width='100%' cellspacing='0' cellpadding='1'>{rows}</table><hr>"
    else:
        rows = "".join(
            f"<tr><td>{n}</td><td>{_e(i['product_name'])}</td><td align='right'>{i['quantity']}</td>"
            f"<td align='right'>{money(i['unit_price'])}</td><td align='right'>{money(i['line_total'])}</td></tr>"
            for n, i in enumerate(items, 1))
        body = ("<h2>INVOICE</h2><table width='100%' cellspacing='0' cellpadding='6' border='1' "
                "style='border-collapse:collapse'><tr bgcolor='#EEEEEE'><th>#</th><th align='left'>Item</th>"
                "<th align='right'>Qty</th><th align='right'>Price</th><th align='right'>Total</th></tr>"
                f"{rows}</table><br>")

    def line(lbl, val, bold=False):
        b1, b2 = ("<b>", "</b>") if bold else ("", "")
        return f"<tr><td>{b1}{lbl}{b2}</td><td align='right'>{b1}{val}{b2}</td></tr>"

    totals = "<table width='100%' cellspacing='0' cellpadding='1'>"
    totals += line("Subtotal", money(sale["subtotal"]))
    if sale["discount"]:
        totals += line("Discount", "- " + money(sale["discount"]))
    if sale["tax"]:
        totals += line(_e(s.get("tax_name") or "Tax"), money(sale["tax"]))
    totals += line("TOTAL", money(sale["total"]), True)
    totals += line(f"Paid ({_e(sale['payment_method'])})", money(sale["paid"]))
    totals += line("Change", money(sale["change_amount"]))
    totals += "</table>"

    foot = ""
    if s.get("receipt_footer"):
        foot += f"<p align='center'>{_e(s['receipt_footer'])}</p>"
    foot += f"<p align='center' style='font-size:{max(pt - 2, 6)}pt'>{db.APP_NAME}</p>"
    doc.setHtml(head + meta + body + totals + foot)
    return doc, paper


def make_printer(paper, doc=None):
    p = QPrinter(QPrinter.HighResolution)
    name = db.get_setting("printer_name")
    if name and name in [i.printerName() for i in QPrinterInfo.availablePrinters()]:
        p.setPrinterName(name)
    width = PAPERS[paper][0]
    if paper == "A4":
        p.setPageSize(QPageSize(QPageSize.A4))
    else:
        height = 297.0
        if doc is not None:
            doc.setTextWidth(width / 25.4 * 96)
            height = max(doc.size().height() / 96 * 25.4 + 14, 60)
        p.setPageSize(QPageSize(QSizeF(width, height), QPageSize.Millimeter, "Receipt"))
    p.setPageMargins(QMarginsF(2, 2, 2, 2), QPageLayout.Millimeter)
    return p


def preview(parent, sale_id):
    try:
        doc, paper = build_document(sale_id)
        printer = make_printer(paper, doc)
        dlg = QPrintPreviewDialog(printer, parent)
        dlg.setWindowTitle("Print Preview")
        dlg.paintRequested.connect(lambda pr: doc.print_(pr))
        dlg.resize(900, 700)
        dlg.exec()
    except Exception as e:  # noqa: BLE001
        warn(parent, f"Could not open the print preview:\n{e}")


def print_receipt(parent, sale_id):
    try:
        doc, paper = build_document(sale_id)
        printer = make_printer(paper, doc)
        if not printer.isValid():
            warn(parent, "No printer found. Install a printer (or 'Microsoft Print to PDF') and "
                         "choose it in Settings > Receipt & Printer.")
            return False
        doc.print_(printer)
        return True
    except Exception as e:  # noqa: BLE001
        warn(parent, f"Printing failed:\n{e}")
        return False


def html_to_pdf(path, html_text):
    w = QPdfWriter(path)
    w.setPageSize(QPageSize(QPageSize.A4))
    w.setPageMargins(QMarginsF(12, 12, 12, 12), QPageLayout.Millimeter)
    doc = QTextDocument()
    doc.setHtml(html_text)
    doc.print_(w)


def receipt_dialog(parent, sale_id, title="Receipt", text=""):
    box = QMessageBox(parent)
    box.setWindowTitle(title)
    box.setIcon(QMessageBox.Information)
    box.setText(text)
    pr = box.addButton("Print Receipt", QMessageBox.AcceptRole)
    pv = box.addButton("Preview", QMessageBox.ActionRole)
    close = box.addButton("Close (Esc)", QMessageBox.RejectRole)
    box.setDefaultButton(pr)          # Enter prints
    box.setEscapeButton(close)        # Esc = new sale
    box.exec()
    clicked = box.clickedButton()
    if clicked is pr:
        print_receipt(parent, sale_id)
    elif clicked is pv:
        preview(parent, sale_id)


def after_sale(parent, sale_id):
    sale, _ = db.get_sale(sale_id)
    if db.get_setting("auto_print") == "1":
        print_receipt(parent, sale_id)
    receipt_dialog(parent, sale_id, "Sale completed",
                   f"Invoice {sale['invoice_no']} saved.\n\nTotal: {money(sale['total'])}\n"
                   f"Change: {money(sale['change_amount'])}")

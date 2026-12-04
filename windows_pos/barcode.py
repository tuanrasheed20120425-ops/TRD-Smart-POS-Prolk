"""Phone-scanner pairing: QR code, local IP discovery and the Scanners page."""
import io
import json
import socket

import qrcode
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QComboBox, QHBoxLayout, QLabel, QVBoxLayout, QWidget)

import database as db
import firewall
from ui_common import (button, card, cell, confirm, label, make_table, selected_data, info, warn)


# When a window (e.g. the Add Product form) wants the next phone scan, it sets this to a function(code) -> str.
scan_sink = None


def local_ips():
    ips = []
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        ips.append(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    try:
        for ip in socket.gethostbyname_ex(socket.gethostname())[2]:
            if not ip.startswith("127.") and ip not in ips:
                ips.append(ip)
    except OSError:
        pass
    return ips or ["127.0.0.1"]


def pair_payload(ip, port):
    """QR content. Lists every local address so the phone can try each one."""
    hosts = [ip] + [h for h in local_ips() if h != ip and not h.startswith("169.254.")]
    return json.dumps({"app": "TRD-POS", "v": 2, "host": ip, "hosts": hosts[:4], "port": int(port),
                       "token": db.get_setting("pair_token")}, separators=(",", ":"))


def qr_pixmap(text, size=280):
    qr = qrcode.QRCode(border=2, box_size=1, error_correction=qrcode.constants.ERROR_CORRECT_L)
    qr.add_data(text)
    qr.make(fit=True)
    qr.box_size = max(3, size // (qr.modules_count + 4))     # whole pixels per module = sharp QR
    img = qr.make_image(fill_color="black", back_color="white")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    pm = QPixmap()
    pm.loadFromData(buf.getvalue(), "PNG")
    return pm


class ScannersPage(QWidget):
    def __init__(self, server):
        super().__init__()
        self.setObjectName("Page")
        self.server = server
        root = QHBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(18)

        left = card()
        left.setFixedWidth(360)
        ll = QVBoxLayout(left)
        ll.setContentsMargins(20, 18, 20, 18)
        ll.addWidget(label("Pair a phone", "H2"))
        ll.addWidget(label("Open the TRD Scanner app and tap 'Pair via QR'.", "Sub"))
        self.qr = QLabel()
        self.qr.setAlignment(Qt.AlignCenter)
        self.qr.setMinimumHeight(290)
        ll.addWidget(self.qr)
        self.ip_combo = QComboBox()
        self.ip_combo.currentIndexChanged.connect(self.update_qr)
        ll.addWidget(label("Laptop Wi-Fi address", "Sub"))
        ll.addWidget(self.ip_combo)
        self.addr = label("", "Sub")
        self.addr.setAlignment(Qt.AlignCenter)
        ll.addWidget(self.addr)
        self.fw = label("", "Sub")
        self.fw.setWordWrap(True)
        self.fw_btn = button("Allow phone connections (Windows Firewall)", "primary", self.fix_firewall)
        if firewall.supported():
            ll.addWidget(self.fw)
            ll.addWidget(self.fw_btn)
        ll.addWidget(button("Generate new pairing code", slot=self.regenerate,
                            tip="Disconnects all phones; they must scan the new QR code."))
        tip = label("Phone and laptop must be on the same Wi-Fi. If the phone stays on 'Connecting…', "
                    "press the firewall button above.", "Sub")
        tip.setWordWrap(True)
        ll.addWidget(tip)
        ll.addStretch()

        right = QVBoxLayout()
        right.addWidget(label("Scanner devices", "H1"))
        self.state = label("", "Sub")
        right.addWidget(self.state)
        self.table = make_table(["Device", "Status", "IP address", "Scans", "Last seen"], 0)
        right.addWidget(self.table, 1)
        row = QHBoxLayout()
        row.addWidget(button("Disconnect", slot=self.disconnect_selected))
        row.addWidget(button("Forget device", "danger", self.forget_selected))
        row.addStretch()
        right.addLayout(row)
        root.addWidget(left)
        root.addLayout(right, 1)
        self.refresh()

    def refresh(self):
        current = self.ip_combo.currentText()
        self.ip_combo.blockSignals(True)
        self.ip_combo.clear()
        self.ip_combo.addItems(local_ips())
        i = self.ip_combo.findText(current)
        self.ip_combo.setCurrentIndex(max(i, 0))
        self.ip_combo.blockSignals(False)
        self.update_qr()
        online = set(self.server.connected_ids())
        devices = db.list_devices()
        self.table.setRowCount(len(devices))
        for r, d in enumerate(devices):
            is_on = d["device_id"] in online
            self.table.setItem(r, 0, cell(d["name"] or d["device_id"][:8], data=d["device_id"], bold=True))
            self.table.setItem(r, 1, cell("● Online" if is_on else "○ Offline",
                                          color="#107C10" if is_on else "#8A8886"))
            self.table.setItem(r, 2, cell(d["last_ip"] or ""))
            self.table.setItem(r, 3, cell(d["scan_count"], right=True))
            self.table.setItem(r, 4, cell(d["last_seen"]))
        if self.isVisible():
            self.update_firewall()
        n = len(online)
        if self.server.running:
            self.state.setText(f"Server running on port {self.server.port} - {n} device(s) connected")
        else:
            self.state.setText(self.server.error or "Scanner server is not running.")

    def update_firewall(self):
        if not firewall.supported():
            return
        port = self.server.port or int(db.get_setting("server_port", "8765"))
        ok = firewall.rule_allows(port)
        self.fw.setText(f"✔ Windows Firewall allows phones on port {port}." if ok else
                        "✖ Windows Firewall is probably blocking your phone. Click the button below "
                        "(Windows will ask for Administrator permission).")
        self.fw.setObjectName("Good" if ok else "Warn")
        self.fw.style().unpolish(self.fw)
        self.fw.style().polish(self.fw)
        self.fw_btn.setText("Re-apply firewall rule" if ok else "Allow phone connections (Windows Firewall)")

    def fix_firewall(self):
        port = self.server.port or int(db.get_setting("server_port", "8765"))
        if firewall.enable(port):
            QTimer.singleShot(3500, self.update_firewall)
        else:
            warn(self, "Administrator permission was not granted, so the firewall was not changed.")

    def update_qr(self):
        ip = self.ip_combo.currentText() or "127.0.0.1"
        port = self.server.port or int(db.get_setting("server_port", "8765"))
        self.qr.setPixmap(qr_pixmap(pair_payload(ip, port)))
        self.addr.setText(f"ws://{ip}:{port}")

    def regenerate(self):
        if confirm(self, "A new pairing code will disconnect all phones. Continue?"):
            db.new_pair_token()
            self.server.disconnect_all()
            self.update_qr()
            info(self, "New pairing code created. Scan the new QR code on each phone.")

    def disconnect_selected(self):
        did = selected_data(self.table)
        if did:
            self.server.disconnect_device(did)

    def forget_selected(self):
        did = selected_data(self.table)
        if did and confirm(self, "Remove this device from the list?"):
            self.server.disconnect_device(did)
            db.forget_device(did)
            self.refresh()

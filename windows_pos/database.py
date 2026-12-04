"""SQLite data layer for TRD Smart POS Pro.

Every function opens its own short-lived connection, so it is safe to call
from the GUI thread and from the scanner-server thread at the same time.
Sales and stock changes run inside explicit transactions.
"""
import hashlib
import os
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timedelta

APP_NAME = "TRD Smart POS Pro"
APP_VERSION = "1.0.0"
COMPANY = "TRD DIGITAL STUDIO"
DEVELOPER = "Tuwan Rasheed Deen"

APP_DIR = os.environ.get("TRD_POS_HOME") or os.path.join(
    os.environ.get("APPDATA") or os.path.expanduser("~"), "TRD-Smart-POS-Pro")
DB_PATH = os.path.join(APP_DIR, "trd_pos.db")
IMG_DIR = os.path.join(APP_DIR, "images")
BACKUP_DIR = os.path.join(APP_DIR, "backups")
for _d in (APP_DIR, IMG_DIR, BACKUP_DIR):
    os.makedirs(_d, exist_ok=True)

SCHEMA = """
CREATE TABLE IF NOT EXISTS categories(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE);
CREATE TABLE IF NOT EXISTS products(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    barcode TEXT UNIQUE,
    sku TEXT,
    purchase_price REAL NOT NULL DEFAULT 0,
    selling_price REAL NOT NULL DEFAULT 0,
    quantity INTEGER NOT NULL DEFAULT 0,
    low_stock_level INTEGER NOT NULL DEFAULT 5,
    category_id INTEGER REFERENCES categories(id) ON DELETE SET NULL,
    image_path TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')));
CREATE INDEX IF NOT EXISTS idx_products_name ON products(name);
CREATE TABLE IF NOT EXISTS users(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    salt TEXT NOT NULL,
    full_name TEXT,
    role TEXT NOT NULL DEFAULT 'cashier',
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')));
CREATE TABLE IF NOT EXISTS sales(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    invoice_no TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL,
    subtotal REAL NOT NULL,
    discount REAL NOT NULL DEFAULT 0,
    tax REAL NOT NULL DEFAULT 0,
    total REAL NOT NULL,
    paid REAL NOT NULL,
    change_amount REAL NOT NULL DEFAULT 0,
    cost_total REAL NOT NULL DEFAULT 0,
    payment_method TEXT NOT NULL DEFAULT 'Cash',
    user_id INTEGER REFERENCES users(id));
CREATE INDEX IF NOT EXISTS idx_sales_date ON sales(created_at);
CREATE TABLE IF NOT EXISTS sale_items(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sale_id INTEGER NOT NULL REFERENCES sales(id) ON DELETE CASCADE,
    product_id INTEGER REFERENCES products(id) ON DELETE SET NULL,
    product_name TEXT NOT NULL,
    barcode TEXT,
    quantity INTEGER NOT NULL,
    unit_price REAL NOT NULL,
    unit_cost REAL NOT NULL DEFAULT 0,
    line_total REAL NOT NULL);
CREATE TABLE IF NOT EXISTS inventory(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    change_qty INTEGER NOT NULL,
    balance INTEGER NOT NULL,
    reason TEXT,
    reference TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')));
CREATE TABLE IF NOT EXISTS settings(
    key TEXT PRIMARY KEY,
    value TEXT);
CREATE TABLE IF NOT EXISTS scanner_devices(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    device_id TEXT NOT NULL UNIQUE,
    name TEXT,
    last_ip TEXT,
    first_seen TEXT NOT NULL,
    last_seen TEXT NOT NULL,
    scan_count INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'offline');
"""

DEFAULT_SETTINGS = {
    "business_name": "TRD DIGITAL STUDIO",
    "business_address": "",
    "business_phone": "",
    "business_email": "",
    "tax_reg_no": "",
    "logo_path": "",
    "currency_code": "LKR",
    "currency_symbol": "Rs.",
    "tax_enabled": "0",
    "tax_name": "VAT",
    "tax_rate": "0",
    "paper_size": "80mm",
    "show_logo": "1",
    "receipt_footer": "Thank you! Come again.",
    "auto_print": "0",
    "printer_name": "",
    "theme_mode": "light",
    "accent": "Blue",
    "server_port": "8765",
    "switch_on_scan": "1",
}


def now_str():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


@contextmanager
def connect():
    con = sqlite3.connect(DB_PATH, timeout=15)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    try:
        yield con
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


def _rows(cur):
    return [dict(r) for r in cur.fetchall()]


def _hash(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 120_000).hex()


def init():
    """Create tables, default settings, default category and admin user."""
    with connect() as con:
        con.executescript(SCHEMA)
        for k, v in DEFAULT_SETTINGS.items():
            con.execute("INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)", (k, v))
        con.execute("INSERT OR IGNORE INTO settings(key,value) VALUES('pair_token',?)",
                    (secrets.token_urlsafe(18),))
        con.execute("INSERT OR IGNORE INTO categories(name) VALUES('General')")
        if not con.execute("SELECT 1 FROM users LIMIT 1").fetchone():
            salt = secrets.token_hex(16)
            con.execute("INSERT INTO users(username,password_hash,salt,full_name,role) VALUES(?,?,?,?,?)",
                        ("admin", _hash("admin123", salt), salt, "Administrator", "admin"))
        con.execute("UPDATE scanner_devices SET status='offline'")


# ------------------------------------------------------------------ settings
def get_setting(key, default=""):
    with connect() as con:
        r = con.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return r["value"] if r and r["value"] is not None else default


def set_settings(values):
    with connect() as con:
        for k, v in values.items():
            con.execute("INSERT INTO settings(key,value) VALUES(?,?) "
                        "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (k, str(v)))


def set_setting(key, value):
    set_settings({key: value})


def all_settings():
    with connect() as con:
        return {r["key"]: r["value"] for r in con.execute("SELECT key,value FROM settings")}


def new_pair_token():
    token = secrets.token_urlsafe(18)
    set_setting("pair_token", token)
    return token


# ---------------------------------------------------------------- categories
def list_categories():
    with connect() as con:
        return _rows(con.execute("SELECT * FROM categories ORDER BY name COLLATE NOCASE"))


def add_category(name):
    name = (name or "").strip()
    if not name:
        raise ValueError("Category name is required.")
    try:
        with connect() as con:
            return con.execute("INSERT INTO categories(name) VALUES(?)", (name,)).lastrowid
    except sqlite3.IntegrityError as e:
        raise ValueError("That category already exists.") from e


def rename_category(cat_id, name):
    name = (name or "").strip()
    if not name:
        raise ValueError("Category name is required.")
    try:
        with connect() as con:
            con.execute("UPDATE categories SET name=? WHERE id=?", (name, cat_id))
    except sqlite3.IntegrityError as e:
        raise ValueError("That category already exists.") from e


def delete_category(cat_id):
    with connect() as con:
        con.execute("DELETE FROM categories WHERE id=?", (cat_id,))


# ------------------------------------------------------------------ products
def list_products(search="", category_id=None, low_only=False):
    sql = ("SELECT p.*, c.name AS category FROM products p "
           "LEFT JOIN categories c ON c.id=p.category_id WHERE 1=1")
    args = []
    if search:
        like = f"%{search.strip()}%"
        sql += " AND (p.name LIKE ? OR p.barcode LIKE ? OR p.sku LIKE ?)"
        args += [like, like, like]
    if category_id:
        sql += " AND p.category_id=?"
        args.append(category_id)
    if low_only:
        sql += " AND p.quantity<=p.low_stock_level"
    sql += " ORDER BY p.name COLLATE NOCASE"
    with connect() as con:
        return _rows(con.execute(sql, args))


def get_product(product_id):
    with connect() as con:
        r = con.execute("SELECT p.*, c.name AS category FROM products p "
                        "LEFT JOIN categories c ON c.id=p.category_id WHERE p.id=?",
                        (product_id,)).fetchone()
    return dict(r) if r else None


def barcode_variants(code):
    code = code.strip()
    v = {code}
    if code.isdigit():
        if len(code) == 12:
            v.add("0" + code)           # UPC-A <-> EAN-13
        if len(code) == 13 and code.startswith("0"):
            v.add(code[1:])
    return list(v)


def find_product(code):
    """Find a product by barcode (preferred) or SKU."""
    code = (code or "").strip()
    if not code:
        return None
    variants = barcode_variants(code)
    marks = ",".join("?" * len(variants))
    with connect() as con:
        r = con.execute(
            f"SELECT p.*, c.name AS category FROM products p LEFT JOIN categories c ON c.id=p.category_id "
            f"WHERE p.barcode IN ({marks}) ORDER BY p.id LIMIT 1", variants).fetchone()
        if not r:
            r = con.execute(
                "SELECT p.*, c.name AS category FROM products p LEFT JOIN categories c ON c.id=p.category_id "
                "WHERE p.sku=? AND p.sku<>'' ORDER BY p.id LIMIT 1", (code,)).fetchone()
    return dict(r) if r else None


def _log_stock(con, product_id, change, balance, reason, ref=""):
    con.execute("INSERT INTO inventory(product_id,change_qty,balance,reason,reference,created_at) "
                "VALUES(?,?,?,?,?,?)", (product_id, change, balance, reason, ref, now_str()))


def save_product(d, product_id=None):
    name = (d.get("name") or "").strip()
    if not name:
        raise ValueError("Product name is required.")
    barcode = (d.get("barcode") or "").strip() or None
    sku = (d.get("sku") or "").strip()
    try:
        pp = round(float(d.get("purchase_price") or 0), 2)
        sp = round(float(d.get("selling_price") or 0), 2)
        qty = int(d.get("quantity") or 0)
        low = int(d.get("low_stock_level") if d.get("low_stock_level") is not None else 5)
    except (TypeError, ValueError) as e:
        raise ValueError("Prices and quantities must be numbers.") from e
    if pp < 0 or sp < 0 or qty < 0 or low < 0:
        raise ValueError("Prices and quantities cannot be negative.")
    cat = d.get("category_id") or None
    img = d.get("image_path") or None
    try:
        with connect() as con:
            if product_id is None:
                pid = con.execute(
                    "INSERT INTO products(name,barcode,sku,purchase_price,selling_price,quantity,"
                    "low_stock_level,category_id,image_path) VALUES(?,?,?,?,?,?,?,?,?)",
                    (name, barcode, sku, pp, sp, qty, low, cat, img)).lastrowid
                if qty:
                    _log_stock(con, pid, qty, qty, "Opening stock")
            else:
                pid = product_id
                old = con.execute("SELECT quantity FROM products WHERE id=?", (pid,)).fetchone()
                if not old:
                    raise ValueError("This product no longer exists.")
                con.execute(
                    "UPDATE products SET name=?,barcode=?,sku=?,purchase_price=?,selling_price=?,quantity=?,"
                    "low_stock_level=?,category_id=?,image_path=? WHERE id=?",
                    (name, barcode, sku, pp, sp, qty, low, cat, img, pid))
                if qty != old["quantity"]:
                    _log_stock(con, pid, qty - old["quantity"], qty, "Edited in product form")
            return pid
    except sqlite3.IntegrityError as e:
        raise ValueError("Another product already uses this barcode.") from e


def delete_product(product_id):
    with connect() as con:
        con.execute("DELETE FROM products WHERE id=?", (product_id,))


def adjust_stock(product_id, delta, reason, ref=""):
    """Add (positive) or remove (negative) stock and record it in the history."""
    delta = int(delta)
    if delta == 0:
        raise ValueError("Quantity change cannot be zero.")
    with connect() as con:
        con.execute("BEGIN IMMEDIATE")
        r = con.execute("SELECT quantity FROM products WHERE id=?", (product_id,)).fetchone()
        if not r:
            raise ValueError("Product not found.")
        new = r["quantity"] + delta
        if new < 0:
            raise ValueError(f"Stock cannot go below zero (current stock {r['quantity']}).")
        con.execute("UPDATE products SET quantity=? WHERE id=?", (new, product_id))
        _log_stock(con, product_id, delta, new, reason, ref)
        return new


def stock_history(search="", limit=1000):
    sql = ("SELECT i.*, p.name AS product_name, p.barcode FROM inventory i "
           "JOIN products p ON p.id=i.product_id WHERE 1=1")
    args = []
    if search:
        like = f"%{search.strip()}%"
        sql += " AND (p.name LIKE ? OR p.barcode LIKE ? OR i.reason LIKE ? OR i.reference LIKE ?)"
        args += [like] * 4
    sql += " ORDER BY i.id DESC LIMIT ?"
    args.append(limit)
    with connect() as con:
        return _rows(con.execute(sql, args))


# --------------------------------------------------------------------- sales
def calc_totals(subtotal, discount, con=None):
    """Return (tax, total) using the tax settings."""
    def get(key, default):
        if con is not None:
            r = con.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
            return r["value"] if r else default
        return get_setting(key, default)
    tax = 0.0
    if get("tax_enabled", "0") == "1":
        try:
            rate = float(get("tax_rate", "0"))
        except ValueError:
            rate = 0.0
        tax = round(max(subtotal - discount, 0) * rate / 100.0, 2)
    return tax, round(subtotal - discount + tax, 2)


def create_sale(items, discount, paid, method="Cash", user_id=1):
    """Atomically create a sale, its items, deduct stock and log inventory."""
    if not items:
        raise ValueError("The cart is empty.")
    with connect() as con:
        con.execute("BEGIN IMMEDIATE")
        lines, subtotal, cost = [], 0.0, 0.0
        for it in items:
            qty = int(it["qty"])
            if qty <= 0:
                raise ValueError("Quantities must be at least 1.")
            p = con.execute("SELECT * FROM products WHERE id=?", (it["product_id"],)).fetchone()
            if not p:
                raise ValueError(f"Product '{it.get('name', '?')}' no longer exists.")
            if p["quantity"] < qty:
                raise ValueError(f"Not enough stock for '{p['name']}' (available {p['quantity']}).")
            price = round(float(it["price"]), 2)
            lines.append((p, qty, price))
            subtotal += price * qty
            cost += p["purchase_price"] * qty
        subtotal, cost = round(subtotal, 2), round(cost, 2)
        discount = min(max(round(float(discount or 0), 2), 0.0), subtotal)
        tax, total = calc_totals(subtotal, discount, con)
        paid = round(float(paid), 2)
        if paid + 0.005 < total:
            raise ValueError("Cash received is less than the total.")
        today = date.today()
        n = con.execute("SELECT COUNT(*) c FROM sales WHERE date(created_at)=?",
                        (today.isoformat(),)).fetchone()["c"] + 1
        invoice = f"INV-{today:%Y%m%d}-{n:04d}"
        while con.execute("SELECT 1 FROM sales WHERE invoice_no=?", (invoice,)).fetchone():
            n += 1
            invoice = f"INV-{today:%Y%m%d}-{n:04d}"
        sale_id = con.execute(
            "INSERT INTO sales(invoice_no,created_at,subtotal,discount,tax,total,paid,change_amount,"
            "cost_total,payment_method,user_id) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (invoice, now_str(), subtotal, discount, tax, total, paid, round(paid - total, 2),
             cost, method, user_id)).lastrowid
        for p, qty, price in lines:
            con.execute(
                "INSERT INTO sale_items(sale_id,product_id,product_name,barcode,quantity,unit_price,"
                "unit_cost,line_total) VALUES(?,?,?,?,?,?,?,?)",
                (sale_id, p["id"], p["name"], p["barcode"], qty, price, p["purchase_price"],
                 round(price * qty, 2)))
            con.execute("UPDATE products SET quantity=quantity-? WHERE id=?", (qty, p["id"]))
            _log_stock(con, p["id"], -qty, p["quantity"] - qty, "Sale", invoice)
        return sale_id


def get_sale(sale_id):
    with connect() as con:
        s = con.execute("SELECT s.*, u.username AS cashier FROM sales s "
                        "LEFT JOIN users u ON u.id=s.user_id WHERE s.id=?", (sale_id,)).fetchone()
        if not s:
            return None, []
        items = _rows(con.execute("SELECT * FROM sale_items WHERE sale_id=? ORDER BY id", (sale_id,)))
    return dict(s), items


def list_sales(start, end, search=""):
    sql = ("SELECT s.*, (SELECT COALESCE(SUM(quantity),0) FROM sale_items WHERE sale_id=s.id) AS items "
           "FROM sales s WHERE date(s.created_at) BETWEEN ? AND ?")
    args = [start, end]
    if search:
        sql += " AND s.invoice_no LIKE ?"
        args.append(f"%{search}%")
    sql += " ORDER BY s.id DESC"
    with connect() as con:
        return _rows(con.execute(sql, args))


# ------------------------------------------------------------------- reports
def sales_by_day(start, end):
    with connect() as con:
        return _rows(con.execute(
            "SELECT date(created_at) AS day, COUNT(*) AS orders, SUM(subtotal) AS subtotal, "
            "SUM(discount) AS discount, SUM(tax) AS tax, SUM(total) AS total, "
            "SUM(subtotal-discount-cost_total) AS profit FROM sales "
            "WHERE date(created_at) BETWEEN ? AND ? GROUP BY day ORDER BY day", (start, end)))


def product_sales(start, end):
    with connect() as con:
        return _rows(con.execute(
            "SELECT si.product_name AS name, COALESCE(si.barcode,'') AS barcode, SUM(si.quantity) AS qty, "
            "SUM(si.line_total) AS revenue, SUM(si.unit_cost*si.quantity) AS cost, "
            "SUM(si.line_total-si.unit_cost*si.quantity) AS profit FROM sale_items si "
            "JOIN sales s ON s.id=si.sale_id WHERE date(s.created_at) BETWEEN ? AND ? "
            "GROUP BY si.product_name, si.barcode ORDER BY qty DESC", (start, end)))


def summary(start, end):
    with connect() as con:
        r = con.execute(
            "SELECT COUNT(*) AS orders, COALESCE(SUM(total),0) AS total, "
            "COALESCE(SUM(subtotal-discount-cost_total),0) AS profit FROM sales "
            "WHERE date(created_at) BETWEEN ? AND ?", (start, end)).fetchone()
        items = con.execute(
            "SELECT COALESCE(SUM(si.quantity),0) AS n FROM sale_items si JOIN sales s ON s.id=si.sale_id "
            "WHERE date(s.created_at) BETWEEN ? AND ?", (start, end)).fetchone()["n"]
    d = dict(r)
    d["items"] = items
    return d


def dashboard_stats():
    today = date.today()
    with connect() as con:
        total = con.execute("SELECT COALESCE(SUM(total),0) v FROM sales").fetchone()["v"]
        orders_today = con.execute("SELECT COUNT(*) v FROM sales WHERE date(created_at)=?",
                                   (today.isoformat(),)).fetchone()["v"]
        sales_today = con.execute("SELECT COALESCE(SUM(total),0) v FROM sales WHERE date(created_at)=?",
                                  (today.isoformat(),)).fetchone()["v"]
        products = con.execute("SELECT COUNT(*) v FROM products").fetchone()["v"]
        low = con.execute("SELECT COUNT(*) v FROM products WHERE quantity<=low_stock_level").fetchone()["v"]
        recent = _rows(con.execute(
            "SELECT s.id, s.invoice_no, s.created_at, s.total, "
            "(SELECT COALESCE(SUM(quantity),0) FROM sale_items WHERE sale_id=s.id) AS items "
            "FROM sales s ORDER BY s.id DESC LIMIT 10"))
        start = (today - timedelta(days=6)).isoformat()
        by_day = {r["d"]: r["t"] for r in con.execute(
            "SELECT date(created_at) d, SUM(total) t FROM sales WHERE date(created_at)>=? GROUP BY d", (start,))}
    chart = []
    for i in range(6, -1, -1):
        d = today - timedelta(days=i)
        chart.append((d.strftime("%a %d"), by_day.get(d.isoformat(), 0) or 0))
    return {"total_sales": total, "orders_today": orders_today, "sales_today": sales_today,
            "products": products, "low_stock": low, "recent": recent, "chart": chart}


# ------------------------------------------------------------------- devices
def upsert_device(device_id, name, ip):
    t = now_str()
    with connect() as con:
        con.execute(
            "INSERT INTO scanner_devices(device_id,name,last_ip,first_seen,last_seen,status) "
            "VALUES(?,?,?,?,?,'online') ON CONFLICT(device_id) DO UPDATE SET name=excluded.name, "
            "last_ip=excluded.last_ip, last_seen=excluded.last_seen, status='online'",
            (device_id, name, ip, t, t))


def device_offline(device_id):
    with connect() as con:
        con.execute("UPDATE scanner_devices SET status='offline', last_seen=? WHERE device_id=?",
                    (now_str(), device_id))


def device_scanned(device_id):
    with connect() as con:
        con.execute("UPDATE scanner_devices SET scan_count=scan_count+1, last_seen=? WHERE device_id=?",
                    (now_str(), device_id))


def list_devices():
    with connect() as con:
        return _rows(con.execute("SELECT * FROM scanner_devices ORDER BY last_seen DESC"))


def forget_device(device_id):
    with connect() as con:
        con.execute("DELETE FROM scanner_devices WHERE device_id=?", (device_id,))


# ------------------------------------------------------------ backup/restore
def backup_to(path):
    src = sqlite3.connect(DB_PATH)
    dst = sqlite3.connect(path)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()


def restore_from(path):
    try:
        probe = sqlite3.connect(path)
        ok = probe.execute("SELECT 1 FROM sqlite_master WHERE name IN ('products','sales')").fetchall()
        probe.close()
    except sqlite3.DatabaseError as e:
        raise ValueError("This file is not a valid TRD Smart POS backup.") from e
    if len(ok) < 2:
        raise ValueError("This file is not a valid TRD Smart POS backup.")
    backup_to(os.path.join(BACKUP_DIR, f"before_restore_{datetime.now():%Y%m%d_%H%M%S}.db"))
    src = sqlite3.connect(path)
    dst = sqlite3.connect(DB_PATH)
    try:
        src.backup(dst)
    finally:
        src.close()
        dst.close()
    init()

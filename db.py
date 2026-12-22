import sqlite3, time
DB = "jiringi.sqlite3"

def conn():
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    return c

def init_db():
    with conn() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS users(
            user_id INTEGER PRIMARY KEY, points INTEGER NOT NULL DEFAULT 0,
            level INTEGER NOT NULL DEFAULT 1, started_at INTEGER NOT NULL DEFAULT 0)""")
        c.execute("""CREATE TABLE IF NOT EXISTS invoices(
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, level INTEGER,
            amount TEXT, comment TEXT UNIQUE, status TEXT DEFAULT 'pending',
            tx_hash TEXT, created_at INTEGER)""")

def get_user(uid):
    with conn() as c:
        r = c.execute("SELECT * FROM users WHERE user_id=?", (uid,)).fetchone()
        return dict(r) if r else None

def create_user(uid):
    with conn() as c:
        c.execute("INSERT OR IGNORE INTO users(user_id) VALUES(?)", (uid,))

def add_points(uid, points, new_start):
    with conn() as c:
        c.execute("UPDATE users SET points=points+?, started_at=? WHERE user_id=?", (points, new_start, uid))

def set_level(uid, level, started_at):
    with conn() as c:
        c.execute("UPDATE users SET level=?, started_at=? WHERE user_id=?", (level, started_at, uid))

def create_invoice(uid, level, amount, comment):
    with conn() as c:
        c.execute("INSERT INTO invoices(user_id,level,amount,comment,created_at) VALUES(?,?,?,?,?)",
                  (uid, level, amount, comment, int(time.time())))

def get_pending_invoices():
    with conn() as c:
        return [dict(r) for r in c.execute("SELECT * FROM invoices WHERE status='pending'").fetchall()]

def mark_paid(invoice_id, tx_hash):
    with conn() as c:
        c.execute("UPDATE invoices SET status='paid', tx_hash=? WHERE id=? AND status='pending'", (tx_hash, invoice_id))

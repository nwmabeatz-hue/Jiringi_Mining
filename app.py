import os, time, json, hmac, hashlib, sqlite3, threading, secrets, base64, logging
from decimal import Decimal
from urllib.parse import parse_qsl
from pathlib import Path

import requests
from fastapi import FastAPI, HTTPException, Header, Request
from fastapi.responses import HTMLResponse, FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

ROOT = Path(__file__).resolve().parent
BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
BOT_USERNAME = os.getenv("BOT_USERNAME", "JiringiMiningBot").strip().lstrip("@")
APP_URL = os.getenv("APP_URL", "").rstrip("/")
TON_WALLET = os.getenv("TON_WALLET", "").strip()
TONCENTER_API_KEY = os.getenv("TONCENTER_API_KEY", "").strip()
TONCENTER = os.getenv("TONCENTER_URL", "https://toncenter.com/api/v2").rstrip("/")
SESSION_SECRET = os.getenv("SESSION_SECRET", "").strip()
DB_PATH = os.getenv("DB_PATH", str(ROOT / "jiringi.db"))
TON_NETWORK = os.getenv("TON_NETWORK", "mainnet").lower()

# Mining rewards are internal game points, not TON.
LEVELS = {
    1: {"price": 0, "rate": 1000},
    2: {"price": 1, "rate": 2500},
    3: {"price": 3, "rate": 5000},
    4: {"price": 5, "rate": 7500},
    5: {"price": 8, "rate": 10000},
    6: {"price": 10, "rate": 15000},
}

MIN_WITHDRAW = 5000

MINING_SECONDS = 24 * 60 * 60
INVOICE_TTL = 15 * 60
logging.basicConfig(level=logging.INFO)
log = logging.getLogger("jiringi")
app = FastAPI(title="Jiringi Mining")
app.mount("/static", StaticFiles(directory=ROOT), name="static")

def db():
    conn = sqlite3.connect(DB_PATH, timeout=20)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    Path(DB_PATH).parent.mkdir(parents=True, exist_ok=True)
    with db() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS users(
            user_id INTEGER PRIMARY KEY, username TEXT, first_name TEXT,
            level INTEGER NOT NULL DEFAULT 1, balance REAL NOT NULL DEFAULT 0,
            mining_started INTEGER, mining_ends INTEGER, wallet TEXT,
            created_at INTEGER NOT NULL)""")
        
       cols = {r["name"] for r in c.execute("PRAGMA table_info(users)")}
        if "mining_last_update" not in cols:
        c.execute("ALTER TABLE users ADD COLUMN mining_last_update INTEGER")
            
        c.execute("""CREATE TABLE IF NOT EXISTS invoices(
            invoice_id TEXT PRIMARY KEY, user_id INTEGER NOT NULL, level INTEGER NOT NULL,
            amount_nano INTEGER NOT NULL, comment TEXT NOT NULL UNIQUE,
            created_at INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'pending',
            tx_hash TEXT UNIQUE)""")
        c.execute("""CREATE TABLE IF NOT EXISTS withdrawals(
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
            amount REAL NOT NULL, wallet TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending',
            created_at INTEGER NOT NULL)""")
        c.execute("CREATE INDEX IF NOT EXISTS idx_invoice_user ON invoices(user_id,status)")
init_db()

def verify_telegram_init_data(init_data: str):
    if not BOT_TOKEN:
        raise HTTPException(503, "BOT_TOKEN تنظیم نشده است.")
    try:
        pairs = dict(parse_qsl(init_data, keep_blank_values=True))
        received_hash = pairs.pop("hash")
        auth_date = int(pairs.get("auth_date", "0"))
        if not auth_date or abs(int(time.time()) - auth_date) > 86400:
            raise ValueError("expired initData")
        data_check = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
        secret_key = hmac.new(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256).digest()
        calculated = hmac.new(secret_key, data_check.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(calculated, received_hash):
            raise ValueError("bad hash")
        user = json.loads(pairs["user"])
        return user
    except Exception:
        raise HTTPException(401, "ورود تلگرام معتبر نیست؛ بازی را از دکمه داخل ربات باز کن.")

def make_session(user_id: int):
    expiry = int(time.time()) + 7 * 86400
    payload = f"{user_id}:{expiry}"
    sig = hmac.new(SESSION_SECRET.encode(), payload.encode(), hashlib.sha256).hexdigest()
    return base64.urlsafe_b64encode(f"{payload}:{sig}".encode()).decode().rstrip("=")

def read_session(token: str):
    try:
        raw = base64.urlsafe_b64decode(token + "=" * (-len(token) % 4)).decode()
        uid, expiry, sig = raw.split(":")
        payload = f"{uid}:{expiry}"
        expected = hmac.new(SESSION_SECRET.encode(), payload.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected) or int(expiry) < int(time.time()):
            raise ValueError()
        return int(uid)
    except Exception:
        raise HTTPException(401, "نشست نامعتبر یا منقضی شده است.")

def current_user(authorization):
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "ابتدا وارد تلگرام شو.")
    return read_session(authorization[7:])

def user_row(uid):
    with db() as c:
        row = c.execute("SELECT * FROM users WHERE user_id=?", (uid,)).fetchone()
    if not row:
        raise HTTPException(404, "کاربر پیدا نشد.")
    return row

def settle_mining(uid):
    now = int(time.time())

    with db() as c:
        u = c.execute(
            "SELECT * FROM users WHERE user_id=?", (uid,)
        ).fetchone()

        if not u:
            return

        start = u["mining_started"]
        end = u["mining_ends"]

        if not start or not end:
            return

        last = u["mining_last_update"] or start
        stop = min(now, end)

        if stop > last:
            rate = LEVELS[int(u["level"])]["rate"]
            earned = (stop - last) * rate / MINING_SECONDS

            c.execute(
                """UPDATE users
                SET balance=balance+?, mining_last_update=?
                WHERE user_id=?""",
                (earned, stop, uid)
            )

        if now >= end:
            c.execute(
                """UPDATE users
                SET mining_started=NULL,
                    mining_ends=NULL,
                    mining_last_update=NULL
                WHERE user_id=?""",
                (uid,)
            )
def user_state(uid):
    settle_mining(uid)
    u = user_row(uid)
    now = int(time.time())
    active = bool(u["mining_started"] and u["mining_ends"] and now < u["mining_ends"])
    return {
        "user_id": uid, "username": u["username"], "first_name": u["first_name"],
        "level": int(u["level"]), "balance": round(float(u["balance"]), 4),
        "rate": LEVELS[int(u["level"])]["rate"], "mining_active": active,
        "mining_started": u["mining_started"], "mining_ends": u["mining_ends"],
        "seconds_left": max(0, int(u["mining_ends"] or 0) - now),
        "wallet": u["wallet"], "withdraw_unlocked": int(u["level"]) >= 2,
        "min_withdraw": MIN_WITHDRAW, "levels": LEVELS
    }

@app.get("/", response_class=HTMLResponse)
def home():
    return FileResponse(ROOT / "index.html")

@app.get("/health")
def health():
    return {"ok": True, "service": "jiringi", "network": TON_NETWORK}

@app.get("/tonconnect-manifest.json")
def ton_manifest():
    if not APP_URL:
        raise HTTPException(503, "APP_URL تنظیم نشده است.")
    return {"url": APP_URL, "name": "Jiringi Mining", "iconUrl": APP_URL + "/static/icon.svg"}

class AuthBody(BaseModel):
    initData: str

@app.post("/api/auth")
def auth(body: AuthBody):
    tg = verify_telegram_init_data(body.initData)
    uid = int(tg["id"])
    with db() as c:
        c.execute("""INSERT INTO users(user_id,username,first_name,created_at)
          VALUES(?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET
          username=excluded.username, first_name=excluded.first_name""",
          (uid, tg.get("username"), tg.get("first_name"), int(time.time())))
    return {"token": make_session(uid), "state": user_state(uid)}

@app.get("/api/state")
def state(authorization: str = Header(default="")):
    return user_state(current_user(authorization))

class WalletBody(BaseModel):
    wallet: str

@app.post("/api/wallet")
def save_wallet(body: WalletBody, authorization: str = Header(default="")):
    uid = current_user(authorization)
    wallet = body.wallet.strip()
    if len(wallet) < 40 or len(wallet) > 80:
        raise HTTPException(400, "آدرس کیف پول معتبر نیست.")
    with db() as c:
        c.execute("UPDATE users SET wallet=? WHERE user_id=?", (wallet, uid))
    return user_state(uid)

@app.post("/api/mine/start")
def start_mining(authorization: str = Header(default="")):
    uid = current_user(authorization)

    settle_mining(uid)

    now = int(time.time())

    with db() as c:
        u = c.execute(
            "SELECT * FROM users WHERE user_id=?", (uid,)
        ).fetchone()

        if u["mining_started"] and u["mining_ends"] and now < u["mining_ends"]:
            raise HTTPException(409, "استخراج هنوز فعال است.")

        c.execute(
            """UPDATE users
            SET mining_started=?,
                mining_ends=?,
                mining_last_update=?
            WHERE user_id=?""",
            (now, now + MINING_SECONDS, now, uid)
        )

    return user_state(uid)

class UpgradeBody(BaseModel):
    level: int

@app.post("/api/upgrade/create")
def create_upgrade(body: UpgradeBody, authorization: str = Header(default="")):
    uid = current_user(authorization)
    target = int(body.level)
    u = user_row(uid)
    if target not in LEVELS or target != int(u["level"]) + 1:
        raise HTTPException(400, "فقط می‌توانی سطح بعدی را ارتقا بدهی.")
    price = LEVELS[target]["price"]
    if price <= 0 or not TON_WALLET:
        raise HTTPException(503, "آدرس دریافت TON در تنظیمات سرور ثبت نشده است.")
    invoice_id = secrets.token_hex(12)
    comment = "JIRINGI-" + invoice_id
    nano = int(Decimal(str(price)) * Decimal(1_000_000_000))
    with db() as c:
        c.execute("INSERT INTO invoices(invoice_id,user_id,level,amount_nano,comment,created_at) VALUES(?,?,?,?,?,?)",
                  (invoice_id, uid, target, nano, comment, int(time.time())))
    return {"invoice_id": invoice_id, "level": target, "price_ton": price,
            "to": TON_WALLET, "amount": str(nano), "comment": comment,
            "valid_until": int(time.time()) + INVOICE_TTL}

def decode_comment(msg):
    if not isinstance(msg, dict):
        return ""
    if msg.get("message"):
        return str(msg["message"]).strip()
    data = msg.get("msg_data") or {}
    body = data.get("body")
    if body:
        try:
            from tonsdk.boc import Cell
            cell = Cell.one_from_boc(base64.b64decode(body))
            sl = cell.begin_parse()
            if sl.read_uint(32) == 0:
                return sl.read_string().strip()
        except Exception:
            pass
    return ""

def find_paid_invoice(invoice):
    headers = {"X-API-Key": TONCENTER_API_KEY} if TONCENTER_API_KEY else {}
    params = {"address": TON_WALLET, "limit": 100, " archival": "false"}
    try:
        r = requests.get(TONCENTER + "/getTransactions", params=params, headers=headers, timeout=20)
        r.raise_for_status()
        txs = r.json().get("result", [])
    except Exception as e:
        log.exception("TON lookup failed: %s", e)
        raise HTTPException(503, "فعلاً بررسی شبکه TON ممکن نیست؛ چند لحظه دیگر دوباره تلاش کن.")
    for tx in txs:
        msg = tx.get("in_msg") or {}
        comment = decode_comment(msg)
        destination = msg.get("destination", "")
        value = int(msg.get("value") or 0)
        if comment == invoice["comment"] and destination and value >= int(invoice["amount_nano"]):
            tx_hash = tx.get("transaction_id", {}).get("hash") or tx.get("hash")
            if tx_hash:
                return tx_hash
    return None

class VerifyBody(BaseModel):
    invoice_id: str

@app.post("/api/upgrade/verify")
def verify_upgrade(body: VerifyBody, authorization: str = Header(default="")):
    uid = current_user(authorization)
    with db() as c:
        inv = c.execute("SELECT * FROM invoices WHERE invoice_id=? AND user_id=?", (body.invoice_id, uid)).fetchone()
    if not inv:
        raise HTTPException(404, "فاکتور پیدا نشد.")
    if inv["status"] == "paid":
        return user_state(uid)
    if int(time.time()) > int(inv["created_at"]) + INVOICE_TTL:
        raise HTTPException(410, "مهلت فاکتور تمام شده؛ فاکتور جدید بساز.")
    tx_hash = find_paid_invoice(inv)
    if not tx_hash:
        raise HTTPException(202, "تراکنش هنوز در شبکه پیدا نشده؛ چند ثانیه دیگر دوباره بررسی کن.")
    with db() as c:
        # Atomic, unique tx_hash prevents replay/double credit.
        c.execute("BEGIN IMMEDIATE")
        cur = c.execute("UPDATE invoices SET status='paid',tx_hash=? WHERE invoice_id=? AND status='pending'",
                        (tx_hash, body.invoice_id))
        if cur.rowcount == 1:
            c.execute("UPDATE users SET level=? WHERE user_id=? AND level=?",
                      (int(inv["level"]), uid, int(inv["level"]) - 1))
    return user_state(uid)

class WithdrawBody(BaseModel):
    amount: float
    wallet: str

@app.post("/api/withdraw")
def withdraw(body: WithdrawBody, authorization: str = Header(default="")):
    uid = current_user(authorization)
    settle_mining(uid)
    u = user_row(uid)
    if int(u["level"]) < 2:
        raise HTTPException(403, "برای برداشت باید حداقل سطح ۲ داشته باشی.")
    if not u["wallet"] or body.wallet.strip() != u["wallet"]:
        raise HTTPException(400, "ابتدا کیف پول خودت را ثبت کن و همان آدرس را وارد کن.")
    if body.amount < MIN_WITHDRAW or body.amount > float(u["balance"]):
        raise HTTPException(400, f"حداقل برداشت {MIN_WITHDRAW} امتیاز است و موجودی کافی لازم است.")
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        c.execute("UPDATE users SET balance=balance-? WHERE user_id=?", (body.amount, uid))
        c.execute("INSERT INTO withdrawals(user_id,amount,wallet,created_at) VALUES(?,?,?,?)",
                  (uid, body.amount, body.wallet.strip(), int(time.time())))
    return {"ok": True, "message": "درخواست برداشت ثبت شد و پس از بررسی مدیر پرداخت می‌شود.", "state": user_state(uid)}

def telegram_call(method, payload):
    if not BOT_TOKEN:
        return {}
    try:
        r = requests.post(f"https://api.telegram.org/bot{BOT_TOKEN}/{method}", json=payload, timeout=20)
        r.raise_for_status()
        return r.json()
    except Exception:
        log.exception("Telegram API error")
        return {}

def bot_loop():
    offset = None
    while True:
        if not BOT_TOKEN:
            time.sleep(10)
            continue
        try:
            params = {"timeout": 25}
            if offset is not None:
                params["offset"] = offset
            res = requests.get(f"https://api.telegram.org/bot{BOT_TOKEN}/getUpdates", params=params, timeout=35).json()
            for upd in res.get("result", []):
                offset = upd["update_id"] + 1
                msg = upd.get("message") or {}
                chat = msg.get("chat", {}).get("id")
                txt = msg.get("text", "")
                if not chat:
                    continue
                if txt.startswith("/start"):
                    if APP_URL:
                        keyboard = {"inline_keyboard": [[{"text": "🟢 ورود به جیرینگی", "web_app": {"url": APP_URL}}]]}
                        telegram_call("sendMessage", {"chat_id": chat, "text": "به جیرینگی خوش اومدی! برای ورود به بازی روی دکمه زیر بزن.", "reply_markup": keyboard})
                        telegram_call("setChatMenuButton", {"chat_id": chat, "menu_button": {"type": "web_app", "text": "جیرینگی", "web_app": {"url": APP_URL}}})
                    else:
                        telegram_call("sendMessage", {"chat_id": chat, "text": "آدرس APP_URL هنوز در تنظیمات سرور ثبت نشده است."})
        except Exception:
            log.exception("Bot polling error")
            time.sleep(5)

@app.on_event("startup")
def startup():
    if SESSION_SECRET and len(SESSION_SECRET) >= 32:
        threading.Thread(target=bot_loop, daemon=True).start()
    else:
        log.warning("SESSION_SECRET missing or too short; bot polling disabled.")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app:app", host="0.0.0.0", port=int(os.getenv("PORT", "8000")))

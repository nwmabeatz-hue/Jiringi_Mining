import os, json, hmac, hashlib, sqlite3, time
from urllib.parse import parse_qsl
from fastapi import FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

DB_PATH = os.getenv('DB_PATH', 'jiringi.db')
BOT_TOKEN = os.getenv('BOT_TOKEN', '').strip()
RATE_PER_HOUR = 10
SESSION_SECONDS = 24 * 60 * 60
LEVELS = {1: {'multiplier': 1, 'price': 0}, 2: {'multiplier': 2, 'price': 1}, 3: {'multiplier': 5, 'price': 5}, 4: {'multiplier': 10, 'price': 10}, 5: {'multiplier': 20, 'price': 20}}

api = FastAPI()
api.add_middleware(CORSMiddleware, allow_origins=['*'], allow_methods=['*'], allow_headers=['*'])


def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with db() as c:
        c.execute('''CREATE TABLE IF NOT EXISTS players (
            user_id INTEGER PRIMARY KEY, username TEXT, first_name TEXT,
            balance REAL NOT NULL DEFAULT 0, level INTEGER NOT NULL DEFAULT 1,
            session_start INTEGER, total_mined REAL NOT NULL DEFAULT 0
        )''')


def validate_init_data(init_data: str):
    if not BOT_TOKEN or not init_data:
        raise HTTPException(401, 'لطفاً بازی را از داخل تلگرام باز کن.')
    try:
        pairs = dict(parse_qsl(init_data, keep_blank_values=True))
        received_hash = pairs.pop('hash')
        auth_date = int(pairs.get('auth_date', '0'))
        if abs(int(time.time()) - auth_date) > 86400:
            raise ValueError('expired')
        data_check_string = '\n'.join(f'{k}={v}' for k, v in sorted(pairs.items()))
        secret_key = hmac.new(b'WebAppData', BOT_TOKEN.encode(), hashlib.sha256).digest()
        calculated = hmac.new(secret_key, data_check_string.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(calculated, received_hash):
            raise ValueError('bad hash')
        user = json.loads(pairs['user'])
        return user
    except Exception:
        raise HTTPException(401, 'اعتبار ورود تلگرام تأیید نشد؛ بازی را دوباره باز کن.')


def player(user):
    init_db()
    with db() as c:
        c.execute('INSERT OR IGNORE INTO players(user_id, username, first_name) VALUES(?,?,?)',
                  (user['id'], user.get('username', ''), user.get('first_name', 'Player')))
        c.execute('UPDATE players SET username=?, first_name=? WHERE user_id=?',
                  (user.get('username', ''), user.get('first_name', 'Player'), user['id']))
        return c.execute('SELECT * FROM players WHERE user_id=?', (user['id'],)).fetchone()


def current_state(row):
    now = int(time.time())
    start = row['session_start']
    active = start is not None and now < start + SESSION_SECONDS
    earned = 0.0
    remaining = 0
    if start is not None:
        elapsed = min(max(now - start, 0), SESSION_SECONDS)
        earned = elapsed / 3600 * RATE_PER_HOUR * LEVELS[row['level']]['multiplier']
        remaining = max(0, start + SESSION_SECONDS - now)
    return {
        'first_name': row['first_name'], 'balance': round(row['balance'], 2),
        'level': row['level'], 'multiplier': LEVELS[row['level']]['multiplier'],
        'rate_per_hour': RATE_PER_HOUR * LEVELS[row['level']]['multiplier'],
        'session_active': active, 'session_started': start,
        'remaining_seconds': remaining, 'pending': round(earned, 2),
        'total_mined': round(row['total_mined'], 2), 'server_time': now,
        'can_collect': start is not None and not active
    }


@api.get('/api/state')
def state(x_telegram_init_data: str = Header(default='')):
    user = validate_init_data(x_telegram_init_data)
    row = player(user)
    return current_state(row)


@api.post('/api/start')
def start_mining(x_telegram_init_data: str = Header(default='')):
    user = validate_init_data(x_telegram_init_data)
    row = player(user)
    now = int(time.time())
    if row['session_start'] is not None and now < row['session_start'] + SESSION_SECONDS:
        return current_state(row)
    with db() as c:
        c.execute('UPDATE players SET session_start=? WHERE user_id=?', (now, user['id']))
        row = c.execute('SELECT * FROM players WHERE user_id=?', (user['id'],)).fetchone()
    return current_state(row)


@api.post('/api/collect')
def collect(x_telegram_init_data: str = Header(default='')):
    user = validate_init_data(x_telegram_init_data)
    row = player(user)
    now = int(time.time())
    start = row['session_start']
    if start is None or now < start + SESSION_SECONDS:
        raise HTTPException(400, 'استخراج هنوز تمام نشده؛ بعد از پایان ۲۴ ساعت می‌توانی برداشت کنی.')
    earned = SESSION_SECONDS / 3600 * RATE_PER_HOUR * LEVELS[row['level']]['multiplier']
    with db() as c:
        c.execute('UPDATE players SET balance=balance+?, total_mined=total_mined+?, session_start=? WHERE user_id=?',
                  (earned, earned, now, user['id']))
        row = c.execute('SELECT * FROM players WHERE user_id=?', (user['id'],)).fetchone()
    return current_state(row)


@api.get('/api/levels')
def levels():
    return [{'level': n, **v} for n, v in LEVELS.items()]

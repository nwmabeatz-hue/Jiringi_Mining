import asyncio, os, uuid, time
from decimal import Decimal
from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from dotenv import load_dotenv
from db import init_db, get_user, create_user, add_points, set_level, create_invoice, get_pending_invoices, mark_paid
from ton import find_payment

load_dotenv()
TOKEN = os.getenv("BOT_TOKEN")
WALLET = os.getenv("TON_WALLET")
TONCENTER_API_KEY = os.getenv("TONCENTER_API_KEY", "")
if not TOKEN or not WALLET:
    raise RuntimeError("Set BOT_TOKEN and TON_WALLET in .env")

bot = Bot(TOKEN)
dp = Dispatcher()

# Points per hour at each level; purchases are transparent game upgrades.
LEVELS = {
    1: {"price": Decimal("0"), "multiplier": 1, "label": "Free"},
    2: {"price": Decimal("1"), "multiplier": 2, "label": "1 TON"},
    3: {"price": Decimal("5"), "multiplier": 5, "label": "5 TON"},
    4: {"price": Decimal("10"), "multiplier": 10, "label": "10 TON"},
    5: {"price": Decimal("20"), "multiplier": 20, "label": "20 TON"},
}
BASE_POINTS_PER_HOUR = 10
SESSION_SECONDS = 24 * 60 * 60

def keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="⛏ Collect / شروع ۲۴ ساعت", callback_data="collect")],
        [InlineKeyboardButton(text="⚡ ارتقای ماینر", callback_data="upgrade"),
         InlineKeyboardButton(text="👛 کیف پول و موجودی", callback_data="wallet")],
    ])

def dashboard(user):
    now = int(time.time())
    elapsed = max(0, min(now - user["started_at"], SESSION_SECONDS)) if user["started_at"] else 0
    earned = int(elapsed / 3600 * BASE_POINTS_PER_HOUR * LEVELS[user["level"]]["multiplier"])
    remaining = max(0, SESSION_SECONDS - elapsed) if user["started_at"] else 0
    return (
        "🌌 <b>Jiringi Mining</b>\n"
        "━━━━━━━━━━━━━━\n"
        f"💎 امتیاز: <b>{user['points'] + earned:,}</b>\n"
        f"👑 سطح: <b>{user['level']}</b>  |  ⚡ سرعت: <b>{LEVELS[user['level']]['multiplier']}x</b>\n"
        + (f"⏳ زمان باقی‌مانده: <b>{remaining//3600:02}:{(remaining%3600)//60:02}:{remaining%60:02}</b>\n" if remaining else "🛑 استخراج متوقف است؛ Collect را بزن.\n")
        + "━━━━━━━━━━━━━━\n"
        "استخراج امتیاز بازی است و فعلاً توکن قابل برداشت یا ارزش تضمین‌شده ندارد."
    )

@dp.message(CommandStart())
async def start(message: Message):
    user = get_user(message.from_user.id)
    if not user:
        create_user(message.from_user.id)
        user = get_user(message.from_user.id)
    await message.answer(dashboard(user), reply_markup=keyboard(), parse_mode="HTML")

@dp.callback_query(F.data == "collect")
async def collect(call: CallbackQuery):
    user = get_user(call.from_user.id)
    now = int(time.time())
    if user["started_at"]:
        elapsed = min(max(0, now - user["started_at"]), SESSION_SECONDS)
        if elapsed < SESSION_SECONDS:
            await call.answer("استخراج هنوز تمام نشده.", show_alert=True)
            return
        earned = int(SESSION_SECONDS / 3600 * BASE_POINTS_PER_HOUR * LEVELS[user["level"]]["multiplier"])
        add_points(call.from_user.id, earned, now)
    else:
        # First activation starts the initial 24-hour session.
        set_level(call.from_user.id, user["level"], now)
    user = get_user(call.from_user.id)
    await call.message.edit_text(dashboard(user), reply_markup=keyboard(), parse_mode="HTML")
    await call.answer("استخراج ۲۴ ساعته فعال شد.")

@dp.callback_query(F.data == "wallet")
async def wallet(call: CallbackQuery):
    user = get_user(call.from_user.id)
    await call.answer()
    await call.message.answer(
        f"💎 امتیاز ثبت‌شده: {user['points']:,}\n"
        f"👑 سطح فعلی: {user['level']}\n"
        f"TON مقصد پرداخت ارتقا:\n<code>{WALLET}</code>\n\n"
        "برای هر خرید، فقط مبلغ و شناسه پرداختی که بات می‌دهد را ارسال کن.",
        parse_mode="HTML"
    )

@dp.callback_query(F.data == "upgrade")
async def upgrade(call: CallbackQuery):
    user = get_user(call.from_user.id)
    rows = []
    for lvl in range(2, 6):
        info = LEVELS[lvl]
        rows.append([InlineKeyboardButton(
            text=f"Level {lvl} · {info['price']} TON · {info['multiplier']}x",
            callback_data=f"buy:{lvl}"
        )])
    await call.answer()
    await call.message.answer("⚡ سطح موردنظر را انتخاب کن:", reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))

@dp.callback_query(F.data.startswith("buy:"))
async def buy(call: CallbackQuery):
    lvl = int(call.data.split(":")[1])
    user = get_user(call.from_user.id)
    if lvl <= user["level"]:
        await call.answer("این سطح را داری یا بالاتر هستی.", show_alert=True)
        return
    invoice = uuid.uuid4().hex[:12].upper()
    comment = f"JM{call.from_user.id}{invoice}"
    create_invoice(call.from_user.id, lvl, str(LEVELS[lvl]["price"]), comment)
    await call.answer()
    await call.message.answer(
        f"🧾 <b>فاکتور ارتقا</b>\nسطح: {lvl}\nمبلغ: <b>{LEVELS[lvl]['price']} TON</b>\n\n"
        f"آدرس مقصد:\n<code>{WALLET}</code>\n\n"
        f"کامنت پرداخت (دقیقاً همین را وارد کن):\n<code>{comment}</code>\n\n"
        "پس از تأیید تراکنش روی شبکه TON، سطح به‌صورت خودکار فعال می‌شود. از ارسال مبلغ متفاوت خودداری کن.",
        parse_mode="HTML"
    )

async def payment_watcher():
    while True:
        try:
            for invoice in get_pending_invoices():
                tx = await find_payment(WALLET, invoice["comment"], Decimal(invoice["amount"]), TONCENTER_API_KEY)
                if tx:
                    mark_paid(invoice["id"], tx)
                    current = get_user(invoice["user_id"])
                    if invoice["level"] > current["level"]:
                        set_level(invoice["user_id"], invoice["level"], current["started_at"])
                    await bot.send_message(invoice["user_id"], f"✅ پرداخت تأیید شد؛ ماینر به سطح {invoice['level']} ارتقا یافت.")
        except Exception as e:
            print("payment watcher error:", repr(e))
        await asyncio.sleep(20)

async def main():
    init_db()
    asyncio.create_task(payment_watcher())
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())

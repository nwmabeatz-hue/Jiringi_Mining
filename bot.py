import asyncio, os
from contextlib import asynccontextmanager
from aiogram import Bot, Dispatcher
from aiogram.filters import CommandStart
from aiogram.types import Message, InlineKeyboardMarkup, InlineKeyboardButton, WebAppInfo
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
import uvicorn

BOT_TOKEN = os.getenv('BOT_TOKEN', '').strip()
APP_URL = os.getenv('APP_URL', '').strip().rstrip('/')

if not BOT_TOKEN:
    raise RuntimeError('Set BOT_TOKEN in Railway Variables')

bot = Bot(BOT_TOKEN)
dp = Dispatcher()

@dp.message(CommandStart())
async def start(message: Message):
    if APP_URL.startswith('https://'):
        kb = InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text='🎮 ورود به بازی Jiringi', web_app=WebAppInfo(url=APP_URL))
        ]])
        await message.answer('به Jiringi Mining خوش اومدی! برای ورود به صفحه بازی روی دکمه زیر بزن.', reply_markup=kb)
    else:
        await message.answer('ربات فعاله؛ برای باز شدن بازی باید آدرس عمومی HTTPS را در متغیر APP_URL قرار بدیم.')

@asynccontextmanager
async def lifespan(app: FastAPI):
    polling_task = asyncio.create_task(dp.start_polling(bot))
    yield
    polling_task.cancel()
    try:
        await polling_task
    except asyncio.CancelledError:
        pass
    await bot.session.close()

app = FastAPI(title='Jiringi Mining Mini App', lifespan=lifespan)
from api import api
app.mount('/api', api)

@app.get('/')
async def home():
    return FileResponse('web/index.html')

app.mount('/static', StaticFiles(directory='web'), name='static')

if __name__ == '__main__':
    port = int(os.getenv('PORT', '8000'))
    uvicorn.run(app, host='0.0.0.0', port=port)

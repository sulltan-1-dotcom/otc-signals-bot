import asyncio
import logging
from datetime import datetime, timedelta
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
import pandas as pd
from ta.trend import MACD, EMAIndicator
from ta.momentum import RSIIndicator

# ================== الإعدادات ==================
BOT_TOKEN = "ضع_توكن_البوت_هنا"
ADMIN_ID = 123456789  # آيديك

SYMBOLS = [
    "EURUSD_otc", "GBPJPY_otc", "USDJPY_otc",
    "AUDUSD_otc", "EURJPY_otc", "GBPUSD_otc"
]

MACD_FAST, MACD_SLOW, MACD_SIGNAL = 5, 13, 5
EMA_PERIOD = 9
RSI_PERIOD = 7
CANDLE_LOOKBACK = 5

MAX_SIGNALS_PER_HOUR = 10
COOLDOWN_MINUTES = 3

signal_history = []
last_signal_time = {}
running = True

# ================== البوت ==================
logging.basicConfig(level=logging.INFO)
bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

def get_candles(symbol: str, limit: int = 80) -> pd.DataFrame:
    """استبدل هذه الدالة بمصدر بيانات حقيقي"""
    import numpy as np
    np.random.seed(hash(symbol + str(datetime.now().minute)) % 99999)
    base = 1.08 if "USD" in symbol else 145
    prices = base + np.cumsum(np.random.randn(limit) * 0.00012)
    return pd.DataFrame({
        "open": prices,
        "high": prices + np.abs(np.random.randn(limit) * 0.00018),
        "low": prices - np.abs(np.random.randn(limit) * 0.00018),
        "close": prices + np.random.randn(limit) * 0.00006,
    })

def analyze(df: pd.DataFrame) -> dict | None:
    if len(df) < 50:
        return None

    macd = MACD(df["close"], MACD_SLOW, MACD_FAST, MACD_SIGNAL)
    df["hist"] = macd.macd_diff()
    df["ema"] = EMAIndicator(df["close"], EMA_PERIOD).ema_indicator()
    df["rsi"] = RSIIndicator(df["close"], RSI_PERIOD).rsi()

    last, prev = df.iloc[-1], df.iloc[-2]

    hist_up = last["hist"] > prev["hist"]
    hist_down = last["hist"] < prev["hist"]
    above_ema = last["close"] > last["ema"]
    below_ema = last["close"] < last["ema"]
    rsi_ok_call = last["rsi"] > 45
    rsi_ok_put = last["rsi"] < 55

    bodies = (df["close"] - df["open"]).abs().tail(CANDLE_LOOKBACK)
    strong = abs(last["close"] - last["open"]) > bodies.mean() * 1.1

    if hist_up and above_ema and strong and rsi_ok_call:
        return {"dir": "CALL", "price": last["close"], "rsi": last["rsi"], "hist": last["hist"]}
    if hist_down and below_ema and strong and rsi_ok_put:
        return {"dir": "PUT", "price": last["close"], "rsi": last["rsi"], "hist": last["hist"]}
    return None

def save_signal(symbol: str, data: dict):
    with open("signals.txt", "a", encoding="utf-8") as f:
        f.write(f"{datetime.now()} | {symbol} | {data['dir']} | {data['price']:.5f} | RSI:{data['rsi']:.1f}\n")

def can_send(symbol: str) -> bool:
    now = datetime.now()
    global signal_history
    signal_history = [t for t in signal_history if now - t < timedelta(hours=1)]
    if len(signal_history) >= MAX_SIGNALS_PER_HOUR:
        return False
    if symbol in last_signal_time:
        if now - last_signal_time[symbol] < timedelta(minutes=COOLDOWN_MINUTES):
            return False
    return True

async def send_signal(symbol: str, data: dict):
    if not can_send(symbol):
        return

    emoji = "🟢 CALL" if data["dir"] == "CALL" else "🔴 PUT"
    text = (
        f"<b>{emoji}</b>\n\n"
        f"الزوج: <code>{symbol}</code>\n"
        f"السعر: <code>{data['price']:.5f}</code>\n"
        f"RSI: <code>{data['rsi']:.1f}</code>\n"
        f"الهستوجرام: <code>{data['hist']:.6f}</code>\n"
        f"الوقت: {datetime.now().strftime('%H:%M:%S')}"
    )

    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📊 الإحصائيات", callback_data="stats")],
        [InlineKeyboardButton(text="⏹ إيقاف/تشغيل", callback_data="toggle")]
    ])

    await bot.send_message(ADMIN_ID, text, parse_mode="HTML", reply_markup=kb)
    save_signal(symbol, data)
    signal_history.append(datetime.now())
    last_signal_time[symbol] = datetime.now()

async def monitor():
    while True:
        if running:
            for sym in SYMBOLS:
                try:
                    df = get_candles(sym)
                    res = analyze(df)
                    if res:
                        await send_signal(sym, res)
                        await asyncio.sleep(1.5)
                except Exception as e:
                    logging.error(f"{sym}: {e}")
        await asyncio.sleep(5)

@dp.message(Command("start"))
async def start(message: types.Message):
    await message.answer(
        "بوت إشارات OTC جاهز.\nيراقب عدة أزواج ويرسل الإشارات تلقائيًا.",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="📊 الإحصائيات", callback_data="stats")],
            [InlineKeyboardButton(text="⏹ إيقاف/تشغيل", callback_data="toggle")]
        ])
    )

@dp.callback_query(F.data == "stats")
async def stats(callback: types.CallbackQuery):
    count = len(signal_history)
    last = max(last_signal_time.values()) if last_signal_time else None
    last_txt = last.strftime("%H:%M:%S") if last else "لا يوجد"
    await callback.message.answer(
        f"<b>الإحصائيات</b>\n"
        f"إشارات آخر ساعة: {count}/{MAX_SIGNALS_PER_HOUR}\n"
        f"آخر إشارة: {last_txt}\n"
        f"الحالة: {'شغال ✅' if running else 'متوقف ⏹'}",
        parse_mode="HTML"
    )
    await callback.answer()

@dp.callback_query(F.data == "toggle")
async def toggle(callback: types.CallbackQuery):
    global running
    running = not running
    await callback.answer("تم التغيير", show_alert=True)

async def main():
    asyncio.create_task(monitor())
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())

import asyncio
import logging
from datetime import datetime
import ccxt
import pandas as pd
import numpy as np
from scipy.signal import argrelextrema
from aiogram import Bot
from ta.momentum import RSIIndicator

# ==================== НАСТРОЙКИ БОТА ====================
TELEGRAM_TOKEN = "9280529252:AAHsGytK0D9GIbcUPvPaYMLAWe_LWZ4PrDE"
USER_CHAT_ID = 653397571
# ========================================================

logging.basicConfig(level=logging.INFO)
bot = Bot(token=TELEGRAM_TOKEN)
exchange = ccxt.bybit({'enableRateLimit': True})
TOLERANCE = 0.025
SYMBOLS = [
    'BTC/USDT:USDT', 'ETH/USDT:USDT', 'SOL/USDT:USDT', 'XRP/USDT:USDT', 'ADA/USDT:USDT', 
    'LINK/USDT:USDT', 'DOT/USDT:USDT', 'MATIC/USDT:USDT', 'UNI/USDT:USDT', 'AVAX/USDT:USDT', 
    'LTC/USDT:USDT', 'ATOM/USDT:USDT', 'XLM/USDT:USDT', 'TRX/USDT:USDT', 'BCH/USDT:USDT', 
    'TON/USDT:USDT', 'SUI/USDT:USDT', 'APT/USDT:USDT', 'OP/USDT:USDT', 'ARB/USDT:USDT', 
    'NEAR/USDT:USDT', 'INJ/USDT:USDT', 'TIA/USDT:USDT', 'RNDR/USDT:USDT', 'FET/USDT:USDT', 
    'STX/USDT:USDT', 'IMX/USDT:USDT', 'FIL/USDT:USDT', 'LDO/USDT:USDT', 'WIF/USDT:USDT'
]
TIMEFRAME = '1h'

def analyze_all_trading_base(df, symbol):
    highs, lows, closes, volumes = df['high'].values, df['low'].values, df['close'].values, df['volume'].values
    current_price = closes[-1]
    
    # # 1. СЛОЙ ТЕХАНАЛИЗА: СКОЛЬЗЯЩИЕ СРЕДНИЕ (EMA 50, 100, 200)
    ema50 = df['close'].ewm(span=50, adjust=False).mean().values
    ema100 = df['close'].ewm(span=100, adjust=False).mean().values
    ema200 = df['close'].ewm(span=200, adjust=False).mean().values
    
    is_bullish_trend = current_price > ema200[-1] and ema50[-1] > ema100[-1]
    is_bearish_trend = current_price < ema200[-1] and ema50[-1] < ema100[-1]
    
    # # 2. СЛОЙ ТЕХАНАЛИЗА: ОСЦИЛЛЯТОРЫ (RSI 14)
    rsi_series = RSIIndicator(close=df['close'], window=14).rsi().values
    current_rsi = rsi_series[-1]
    prev_rsi = rsi_series[-2]
    
    # # 3. СЛОЙ ТЕХАНАЛИЗА: ОБЪЕМЫ (фильтр ложных пробоев)
    average_volume = np.mean(volumes[-20:])
    current_volume = volumes[-1]
    is_volume_confirmed = current_volume > (average_volume * 1.3)  # Всплеск объема на 30%+
    
    # Поиск пиков и впадин графиков для Price Action
    p_idx = argrelextrema(highs, np.greater, order=5)[0]
    t_idx = argrelextrema(lows, np.less, order=5)[0]

    # =========================================================================
    # # СТРАТЕГИЯ №1: КОРПОРАТИВНЫЕ СИГНАЛЫ ИНДИКАТОРОВ (ДИВЕРГЕНЦИИ И ПЕРЕКРЕСТКИ)
    # =========================================================================

    # Бычий Золотой Крест (EMA 50 пересекает EMA 200 снизу вверх)
    if ema50[-2] <= ema200[-2] and ema50[-1] > ema200[-1]:
        return {"p": "🔱 Смена тренда: ЗОЛОТОЙ КРЕСТ (EMA 50/200)", "d": "🟢 ЛОНГ", "entry": current_price, "sl": current_price * 0.97, "tp": current_price * 1.03}

    # Медвежий Крест Смерти (EMA 50 пересекает EMA 200 сверху вниз)
    if ema50[-2] >= ema200[-2] and ema50[-1] < ema200[-1]:
        return {"p": "🔱 Смена тренда: КРЕСТ СМЕРТИ (EMA 50/200)", "d": "🔴 ШОРТ", "entry": current_price, "sl": current_price * 1.03, "tp": current_price * 0.97}

    # Бычья дивергенция RSI на экстремумах (Цена падает, а сила покупателей растет)
    if len(t_idx) >= 2:
        if lows[t_idx[-1]] < lows[t_idx[-2]] and rsi_series[t_idx[-1]] > rsi_series[t_idx[-2]] and prev_rsi < 30:
            return {"p": "⚡ Опережающий сигнал: БЫЧЬЯ ДИВЕРГЕНЦИЯ RSI", "d": "🟢 ЛОНГ", "entry": current_price, "sl": lows[t_idx[-1]] * 0.99, "tp": current_price * 1.06}

    # Медвежья дивергенция RSI (Цена растет, а RSI падает)
    if len(p_idx) >= 2:
        if highs[p_idx[-1]] > highs[p_idx[-2]] and rsi_series[p_idx[-1]] < rsi_series[p_idx[-2]] and prev_rsi > 70:
            return {"p": "⚡ Опережающий сигнал: МЕДВЕЖЬЯ ДИВЕРГЕНЦИЯ RSI", "d": "🔴 ШОРТ", "entry": current_price, "sl": highs[p_idx[-1]] * 1.01, "tp": current_price * 0.94}

    # =========================================================================
    # # СТРАТЕГИЯ №2: ГЕОМЕТРИЯ С ФИЛЬТРАЦИЕЙ ПО ТРЕНДУ И ОБЪЕМУ (Умный Price Action)
    # =========================================================================

    # ПАТТЕРНЫ НА ШОРТ (Борьба за ликвидность на нисходящем тренде)
    if is_bearish_trend and len(p_idx) >= 3 and len(t_idx) >= 2:
        p1, p2, p3 = highs[p_idx[-3]], highs[p_idx[-2]], highs[p_idx[-1]]
        t1, t2 = lows[t_idx[-2]], lows[t_idx[-1]]

        # 1. Голова и Плечи (С подтверждением объема на пробое линии шеи)
        if p2 > p1 and p2 > p3 and abs(p1 - p3) / p1 < TOLERANCE and current_price <= t2 and is_volume_confirmed:
            return {"p": "👤 Паттерн: Голова и Плечи + [Объем подтвержден]", "d": "🔴 ШОРТ", "entry": current_price, "sl": p3, "tp": current_price - (p2 - t2)}

        # 2. Двойная Вершина
        if abs(p2 - p3) / p2 < TOLERANCE and p3 > p1 and current_price <= t2:
            return {"p": "M Паттерн: Двойная Вершина + [Глобальный Тренд]", "d": "🔴 ШОРТ", "entry": current_price, "sl": max(p2, p3), "tp": current_price - (max(p2, p3) - t2)}

        # 3. Восходящий Клин (Медвежий)
        if p3 > p2 and p2 > p1 and t2 > t1 and (p3 - t2) < (p2 - t1) and current_price <= t2:
            return {"p": "📐 Паттерн: Восходящий Клин", "d": "🔴 ШОРТ", "entry": current_price, "sl": p3, "tp": current_price - (p3 - t1)}

        # 4. Медвежий Расширяющийся Треугольник
        if p3 > p2 and t2 < t1 and current_price <= t2:
            return {"p": "📢 Паттерн: Расширяющийся Треугольник (Медвежий)", "d": "🔴 ШОРТ", "entry": current_price, "sl": p3, "tp": current_price - (p3 - t2)}

    if is_bearish_trend and len(p_idx) >= 4 and len(t_idx) >= 3:
        p1, p2, p3, p4 = highs[p_idx[-4]], highs[p_idx[-3]], highs[p_idx[-2]], highs[p_idx[-1]]
        t1, t2, t3 = lows[t_idx[-3]], lows[t_idx[-2]], lows[t_idx[-1]]

        # 5. Тройная Вершина
        if abs(p2 - p3) / p2 < TOLERANCE and abs(p3 - p4) / p3 < TOLERANCE and current_price <= min(t2, t3):
            return {"p": "🏛️ Паттерн: Тройная Вершина", "d": "🔴 ШОРТ", "entry": current_price, "sl": p4, "tp": current_price - (p4 - min(t2, t3))}

    # ПАТТЕРНЫ НА ЛОНГ (Покупки крупного капитала на сильном восходящем тренде)
    if is_bullish_trend and len(t_idx) >= 3 and len(p_idx) >= 2:
        t1, t2, t3 = lows[t_idx[-3]], lows[t_idx[-2]], lows[t_idx[-1]]
        p1, p2 = highs[p_idx[-2]], highs[p_idx[-1]]

        # # 6. Перевернутая Голова и Плечи
        if t2 < t1 and t2 < t3 and abs(t1 - t3) / t1 < TOLERANCE and current_price >= p2 and is_volume_confirmed:
            return {"p": "🔄 Паттерн: Перевернутая ГиП + [Объем подтвержден]", "d": "🟢 ЛОНГ", "entry": current_price, "sl": t3, "tp": current_price + (p2 - t2)}

        # # 7. Двойное Дно
        if abs(t2 - t3) / t2 < TOLERANCE and t3 < t1 and current_price >= p2:
            return {"p": "W Паттерн: Двойное Дно + [Глобальный Тренд]", "d": "🟢 ЛОНГ", "entry": current_price, "sl": min(t2, t3), "tp": current_price + (p2 - min(t2, t3))}

        # # 8. Нисходящий Клин (Бычий клин накопления)
        if t3 < t2 and t2 < t1 and p2 < p1 and (p2 - t3) < (p1 - t2) and current_price >= p2:
            return {"p": "📐 Паттерн: Нисходящий Клин (Бычий)", "d": "🟢 ЛОНГ", "entry": current_price, "sl": t3, "tp": current_price + (p1 - t3)}

        # # 9. Бычий Расширяющийся Треугольник
        if t3 < t2 and p2 > p1 and current_price >= p2:
            return {"p": "📢 Паттерн: Расширяющийся Треугольник (Бычий)", "d": "🟢 ЛОНГ", "entry": current_price, "sl": t3, "tp": current_price + (p2 - t3)}

    if is_bullish_trend and len(t_idx) >= 4 and len(p_idx) >= 3:
        t1, t2, t3, t4 = lows[t_idx[-4]], lows[t_idx[-3]], lows[t_idx[-2]], lows[t_idx[-1]]
        p1, p2, p3 = highs[p_idx[-3]], highs[p_idx[-2]], highs[p_idx[-1]]

        # # 10. Тройное Дно
        if abs(t2 - t3) / t2 < TOLERANCE and abs(t3 - t4) / t3 < TOLERANCE and current_price >= max(p2, p3):
            return {"p": "🏛️ Тройное Дно", "d": "🟢 ЛОНГ", "entry": current_price, "sl": t4, "tp": current_price + (max(p2, p3) - t4)}

    return None

async def scan_market():
    for symbol in SYMBOLS:
        try:
            bars = exchange.fetch_ohlcv(symbol, timeframe=TIMEFRAME, limit=250)
            df = pd.DataFrame(bars, columns=['timestamp', 'open', 'high', 'low', 'close', 'volume'])
            sig = analyze_all_trading_base(df, symbol)

            if sig:
                pattern_name = sig.get('p', 'Неизвестно')
                direction = sig.get('d', 'Неизвестно')

                message = (
                    f"⚠️ **СИСТЕМА АНАЛИЗА «БАЗА ТРЕЙДИНГА»** ⚠️\n\n"
                    f"📊 **Актив:** {symbol}\n"
                    f"📈 **Стратегия:** {pattern_name}\n"
                    f"⚡ **Направление:** {direction}\n\n"
                    f"🟢 **Точка входа:** {sig['entry']:.4f}\n"
                    f"🛑 **Stop Loss (Риск):** {sig['sl']:.4f}\n"
                    f"🎯 **Take Profit (Цель):** {sig['tp']:.4f}"
                )

                await bot.send_message(chat_id=USER_CHAT_ID, text=message, parse_mode="Markdown")
                print(f"Комплексный сигнал отправлен по активу {symbol}")
                
            await asyncio.sleep(0.1)

        except Exception as e:
            print(f"Ошибка при обработке {symbol}: {e}")
            pass

async def main():
    print("Бот на паттерны запущен и сканирует рынок...")
    try:
        await bot.send_message(chat_id=USER_CHAT_ID, text="🚀 Бот-сканер Bybit успешно запущен на сервере Render!")
    except Exception as e:
        print(f"Ошибка Telegram: {e}")
    
    # Создаем фиктивный сервер, чтобы Render не блокировал работу на тарифе Free
    try:
        server = await asyncio.start_server(lambda r, w: None, '0.0.0.0', 10000)
        asyncio.create_task(server.serve_forever())
    except Exception:
        pass

    while True:
        await scan_market()
        print(f"[{datetime.now().strftime('%H:%M:%S')}] Сканирование завершено. Ждем 15 минут...")
        await asyncio.sleep(900)

if __name__ == '__main__':
    logging.basicConfig(level=logging.INFO)
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        logging.info("Бот остановлен")



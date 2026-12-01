import os
import time
import threading
import requests
import yfinance as yf
import pandas as pd
import ta
from flask import Flask, jsonify

app = Flask(__name__)

# --- MULTI-SYMBOL SETTINGS (10 SYMBOLS) ---
SYMBOLS = {
    "^NSEI": "NIFTY 50",
    "^NSEBANK": "BANK NIFTY",
    "NIFTY_FIN_SERVICE.NS": "FIN NIFTY",
    "NIFTY_MID_SELECT.NS": "NIFTY MIDCAP SELECT",
    "NIFTY_NEXT_50.NS": "NIFTY NEXT 50",
    "^INDIAVIX": "INDIA VIX",
    "^BSESN": "SENSEX",
    "^BSEBANKEX": "BANKEX",
    "CL=F": "CRUDE OIL",
    "GC=F": "GOLD"
}
INTERVAL = "15m" 

TG_TOKEN = os.environ.get("TG_TOKEN", "")
TG_CHAT = os.environ.get("TG_CHAT", "")

# ஒவ்வொரு சிம்பலுக்கும் லாஸ்ட் சிக்னலை தனித்தனியா சேமிக்க
last_signals = {sym: "NONE" for sym in SYMBOLS.keys()}

def send_tg(msg):
    if not TG_TOKEN or not TG_CHAT:
        return
    try:
        url = f"https://api.telegram.org/bot{TG_TOKEN}/sendMessage"
        res = requests.post(url, json={"chat_id": TG_CHAT, "text": msg}, timeout=10)
        if res.status_code != 200:
            print(f"❌ Telegram Error: {res.text}")
    except Exception as e:
        print(f"❌ TG Exception: {e}")

def calculate_supertrend(df, period=14, multiplier=3.0):
    hl2 = (df['High'] + df['Low']) / 2
    atr = ta.volatility.AverageTrueRange(df['High'], df['Low'], df['Close'], window=period).average_true_range()
    
    upperband = hl2 + (multiplier * atr)
    lowerband = hl2 - (multiplier * atr)
    
    final_upperband = upperband.copy()
    final_lowerband = lowerband.copy()
    
    for i in range(1, len(df)):
        if upperband.iloc[i] < final_upperband.iloc[i-1] or df['Close'].iloc[i-1] > final_upperband.iloc[i-1]:
            final_upperband.iloc[i] = upperband.iloc[i]
        else:
            final_upperband.iloc[i] = final_upperband.iloc[i-1]
            
        if lowerband.iloc[i] > final_lowerband.iloc[i-1] or df['Close'].iloc[i-1] < final_lowerband.iloc[i-1]:
            final_lowerband.iloc[i] = lowerband.iloc[i]
        else:
            final_lowerband.iloc[i] = final_lowerband.iloc[i-1]

    supertrend = pd.Series(index=df.index, dtype=float)
    direction = pd.Series(index=df.index, dtype=int)
    
    for i in range(1, len(df)):
        if df['Close'].iloc[i] > final_upperband.iloc[i-1]:
            direction.iloc[i] = 1
        elif df['Close'].iloc[i] < final_lowerband.iloc[i-1]:
            direction.iloc[i] = -1
        else:
            direction.iloc[i] = direction.iloc[i-1]
            
        if direction.iloc[i] == 1:
            supertrend.iloc[i] = final_lowerband.iloc[i]
        else:
            supertrend.iloc[i] = final_upperband.iloc[i]
            
    return direction, supertrend

def get_signal_data(symbol):
    try:
        df = yf.download(tickers=symbol, period="5d", interval=INTERVAL, progress=False)
        if len(df) < 50:
            return None

        if isinstance(df.columns, pd.MultiIndex):
            df.columns = [col[0] for col in df.columns]

        trend, st_line = calculate_supertrend(df, period=14, multiplier=3.0)
        
        current_trend = trend.iloc[-1]
        prev_trend = trend.iloc[-2]
        current_price = df['Close'].iloc[-1]

        signal = "NONE"
        if prev_trend == -1 and current_trend == 1:
            signal = "BUY"
        elif prev_trend == 1 and current_trend == -1:
            signal = "SELL"

        return {
            "price": float(current_price),
            "trend": int(current_trend),
            "signal": signal
        }
    except Exception as e:
        print(f"❌ {symbol} Error: {e}")
        return None

def check_market_and_alert(sym, name):
    data = get_signal_data(sym)
    if not data:
        return
        
    signal = data["signal"]
    
    # டுப்ளிகேட் அலர்ட் வராம இருக்க செக் பண்றோம்
    if signal != "NONE" and signal != last_signals[sym]:
        msg = f"🚨 ALGO ALERT: {signal}\nSymbol: {name} ({sym})\nPrice: {data['price']:.2f}"
        send_tg(msg)
        last_signals[sym] = signal
    elif signal == "NONE":
        last_signals[sym] = "NONE"

def bot_loop():
    while True:
        print("🔄 Checking All Markets...")
        for sym, name in SYMBOLS.items():
            check_market_and_alert(sym, name)
            time.sleep(2) # Yahoo Finance-ஐ அதிகமா துரத்தாம இருக்க 2 செகண்ட் கேப்
        time.sleep(900) # 15 minutes wait

@app.route('/')
def home():
    return "Multi-Symbol Algo Bot is Running!"

@app.route('/test_tg')
def test_tg():
    send_tg("✅ Multi-Symbol Test Message! Telegram is working.")
    return "Test message sent. Check your Telegram app."

@app.route('/check_signal')
def check_signal():
    # எல்லா சிம்பல்ஸோட தற்போதைய நிலையையும் காட்டும்
    results = {}
    for sym, name in SYMBOLS.items():
        results[name] = get_signal_data(sym)
    return jsonify(results)

if __name__ == "__main__":
    t = threading.Thread(target=bot_loop)
    t.daemon = True
    t.start()
    
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)

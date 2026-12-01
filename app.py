import os
import time
import threading
import requests
import yfinance as yf
import pandas as pd
import ta
from flask import Flask, jsonify

app = Flask(__name__)

# --- MULTI-SYMBOL SETTINGS ---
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

# ஆக்டிவ் டிரேட்களை நினைவு வைக்க (Entry, SL, Target)
active_trades = {} 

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
            
    return direction, supertrend, atr

def check_market_and_alert(sym, name):
    try:
        df = yf.download(tickers=sym, period="5d", interval=INTERVAL, progress=False)
        if len(df) < 50:
            return

        if isinstance(df.columns, pd.MultiIndex):
            df.columns = [col[0] for col in df.columns]

        trend, st_line, atr = calculate_supertrend(df, period=14, multiplier=3.0)
        
        current_trend = trend.iloc[-1]
        prev_trend = trend.iloc[-2]
        current_price = df['Close'].iloc[-1]
        current_low = df['Low'].iloc[-1]
        current_high = df['High'].iloc[-1]
        current_atr = atr.iloc[-1]

        # 1. CHECK IF THERE IS AN ACTIVE TRADE FOR THIS SYMBOL
        if sym in active_trades:
            trade = active_trades[sym]
            
            if trade["side"] == "BUY":
                if current_price <= trade["sl"]:
                    send_tg(f"🛑 SL HIT\nSymbol: {name}\nPrice: {current_price:.2f}")
                    del active_trades[sym]
                    return # Exit this function, wait for next cycle
                elif current_price >= trade["target"]:
                    send_tg(f"🎯 TARGET HIT\nSymbol: {name}\nPrice: {current_price:.2f}")
                    del active_trades[sym]
                    return
                    
            elif trade["side"] == "SELL":
                if current_price >= trade["sl"]:
                    send_tg(f"🛑 SL HIT\nSymbol: {name}\nPrice: {current_price:.2f}")
                    del active_trades[sym]
                    return
                elif current_price <= trade["target"]:
                    send_tg(f"🎯 TARGET HIT\nSymbol: {name}\nPrice: {current_price:.2f}")
                    del active_trades[sym]
                    return

        # 2. CHECK FOR NEW ENTRIES
        signal = "NONE"
        if prev_trend == -1 and current_trend == 1:
            signal = "BUY"
        elif prev_trend == 1 and current_trend == -1:
            signal = "SELL"

        if signal != "NONE" and signal != last_signals[sym]:
            if signal == "BUY":
                # Calculate SL and Target like Pine Script
                sl = current_low - (current_atr * 5)
                risk = abs(current_price - sl)
                target = current_price + risk # 1:1 R:R (TP2)
                
                active_trades[sym] = {"side": "BUY", "entry": current_price, "sl": sl, "target": target}
                msg = f"🚨 ALGO ALERT: BUY\nSymbol: {name}\nPrice: {current_price:.2f}\nSL: {sl:.2f}\nTarget: {target:.2f}"
                send_tg(msg)
                
            elif signal == "SELL":
                sl = current_high + (current_atr * 5)
                risk = abs(sl - current_price)
                target = current_price - risk
                
                active_trades[sym] = {"side": "SELL", "entry": current_price, "sl": sl, "target": target}
                msg = f"🚨 ALGO ALERT: SELL\nSymbol: {name}\nPrice: {current_price:.2f}\nSL: {sl:.2f}\nTarget: {target:.2f}"
                send_tg(msg)

            last_signals[sym] = signal
            
        elif signal == "NONE" and sym not in active_trades:
             last_signals[sym] = "NONE"

    except Exception as e:
        print(f"❌ {sym} Error: {e}")

def bot_loop():
    while True:
        print("🔄 Checking All Markets...")
        for sym, name in SYMBOLS.items():
            check_market_and_alert(sym, name)
            time.sleep(2) # Yahoo Finance gap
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
    results = {}
    for sym, name in SYMBOLS.items():
        results[name] = {"active_trade": active_trades.get(sym, "None")}
    return jsonify(results)

if __name__ == "__main__":
    t = threading.Thread(target=bot_loop)
    t.daemon = True
    t.start()
    
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)

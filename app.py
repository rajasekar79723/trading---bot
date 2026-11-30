import os
import requests
import yfinance as yf
import pandas as pd
import ta
from flask import Flask, jsonify

app = Flask(__name__)

SYMBOL = "^NSEI" 
INTERVAL = "15m" 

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

@app.route('/')
def home():
    return "Algo Bot is Running!"

@app.route('/check_signal')
def check_signal():
    try:
        df = yf.download(tickers=SYMBOL, period="5d", interval=INTERVAL, progress=False)
        df.columns = [col[0] for col in df.columns] 
        
        if len(df) < 50:
            return jsonify({"error": "Not enough data"})

        trend, st_line = calculate_supertrend(df, period=14, multiplier=3.0)
        
        current_trend = trend.iloc[-1]
        prev_trend = trend.iloc[-2]
        current_price = df['Close'].iloc[-1]

        signal = "NONE"
        if prev_trend == -1 and current_trend == 1:
            signal = "BUY"
        elif prev_trend == 1 and current_trend == -1:
            signal = "SELL"

        return jsonify({
            "symbol": SYMBOL,
            "current_price": float(current_price),
            "trend": int(current_trend),
            "signal": signal
        })
    except Exception as e:
        return jsonify({"error": str(e)})

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)

@app.route('/test_tg')
def test_tg():
    send_tg("✅ Test Message from Railway Bot! If you see this, Telegram is working perfectly.")
    return "Test message sent. Check your Telegram app."

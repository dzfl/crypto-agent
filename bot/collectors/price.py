import requests
import numpy as np

BINANCE_BASE = "https://api.binance.com"


def fetch_klines(symbol="BTCUSDT", interval="1h", limit=50):
    resp = requests.get(f"{BINANCE_BASE}/api/v3/klines",
                        params={"symbol": symbol, "interval": interval, "limit": limit}, timeout=10)
    resp.raise_for_status()
    return resp.json()


def fetch_ticker(symbol="BTCUSDT"):
    resp = requests.get(f"{BINANCE_BASE}/api/v3/ticker/24hr",
                        params={"symbol": symbol}, timeout=10)
    resp.raise_for_status()
    d = resp.json()
    return {"price": float(d["lastPrice"]), "change_pct": float(d["priceChangePercent"]),
            "volume": float(d["volume"]), "high": float(d["highPrice"]), "low": float(d["lowPrice"])}


def calc_rsi(closes, period=14):
    if len(closes) < period + 1:
        return 50.0
    deltas = [closes[i] - closes[i-1] for i in range(1, len(closes))]
    gains = [d if d > 0 else 0 for d in deltas[-period:]]
    losses = [-d if d < 0 else 0 for d in deltas[-period:]]
    avg_gain = sum(gains) / period
    avg_loss = sum(losses) / period
    if avg_loss == 0:
        return 100.0
    return round(100 - (100 / (1 + avg_gain / avg_loss)), 2)


def calc_ma(closes, period):
    if len(closes) < period:
        return closes[-1]
    return round(sum(closes[-period:]) / period, 2)


def calc_bollinger(closes, period=20, sigma=2.0):
    if len(closes) < period:
        p = closes[-1]
        return {"upper": p, "mid": p, "lower": p}
    window = closes[-period:]
    mid = sum(window) / period
    std = float(np.std(window))
    return {"upper": round(mid + sigma * std, 2), "mid": round(mid, 2),
            "lower": round(mid - sigma * std, 2)}


def get_market_data(symbol="BTCUSDT"):
    klines = fetch_klines(symbol, limit=50)
    closes = [float(k[4]) for k in klines]
    ticker = fetch_ticker(symbol)
    rsi = calc_rsi(closes)
    ma7 = calc_ma(closes, 7)
    ma25 = calc_ma(closes, 25)
    bb = calc_bollinger(closes)
    price = ticker["price"]
    if price > bb["upper"]:
        bb_pos = "上限突破（過熱気味）"
    elif price < bb["lower"]:
        bb_pos = "下限突破（売られすぎ）"
    else:
        bb_pos = "バンド内"
    ma_trend = "短期MA > 長期MA（上昇トレンド）" if ma7 > ma25 else "短期MA < 長期MA（下降トレンド）"
    return {"symbol": symbol, "price": price, "change_24h_pct": ticker["change_pct"],
            "volume_24h": ticker["volume"], "high_24h": ticker["high"], "low_24h": ticker["low"],
            "rsi_14": rsi, "ma_7": ma7, "ma_25": ma25,
            "bb_upper": bb["upper"], "bb_mid": bb["mid"], "bb_lower": bb["lower"],
            "bb_position": bb_pos, "ma_trend": ma_trend, "closes_recent": closes[-10:]}


def format_market_data_for_prompt(data):
    return f"""
【現在の市場データ（{data['symbol']}）】
現在価格    : ${data['price']:,.2f}
24時間変動  : {data['change_24h_pct']:+.2f}%
24時間高値  : ${data['high_24h']:,.2f}
24時間安値  : ${data['low_24h']:,.2f}

【テクニカル指標】
RSI(14)     : {data['rsi_14']} {"（買われすぎ）" if data['rsi_14'] > 70 else "（売られすぎ）" if data['rsi_14'] < 30 else "（中立）"}
MA(7)       : ${data['ma_7']:,.2f}
MA(25)      : ${data['ma_25']:,.2f}
トレンド     : {data['ma_trend']}
BB上限       : ${data['bb_upper']:,.2f}
BB中央       : ${data['bb_mid']:,.2f}
BB下限       : ${data['bb_lower']:,.2f}
BB位置       : {data['bb_position']}
""".strip()

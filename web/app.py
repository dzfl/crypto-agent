"""
Phase 1 ダッシュボード - FastAPI バックエンド
Phase 5でWebSocketによるリアルタイム更新に移行する。
"""

import json
import sqlite3
from pathlib import Path
from fastapi import FastAPI
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

DB_PATH = Path("/app/data/crypto_bot.db")

app = FastAPI(title="AI Trading Bot Dashboard")
app.mount("/static", StaticFiles(directory="static"), name="static")


def query(sql: str, params: tuple = ()) -> list:
    if not DB_PATH.exists():
        return []
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    rows = conn.execute(sql, params).fetchall()
    conn.close()
    return [dict(r) for r in rows]


@app.get("/", response_class=HTMLResponse)
def index():
    return Path("static/index.html").read_text(encoding="utf-8")


@app.get("/api/portfolio")
def api_portfolio():
    """各エージェントのポートフォリオ＋感情状態を統合して返す"""
    portfolios = {p["agent_id"]: p for p in query("SELECT * FROM portfolio")}
    states     = {s["agent_id"]: s for s in query("SELECT * FROM agent_state")}

    # 最新BTC価格を直近取引から取得
    latest_price_row = query(
        "SELECT price FROM trades ORDER BY id DESC LIMIT 1"
    )
    latest_price = latest_price_row[0]["price"] if latest_price_row else 0

    result = []
    for aid in ("agent_a", "agent_b", "agent_c"):
        p = portfolios.get(aid, {})
        s = states.get(aid, {})
        if not p:
            continue
        usdt       = p.get("usdt", 0)
        btc        = p.get("btc", 0)
        entry      = p.get("entry_price", 0)
        initial    = p.get("initial_usdt", 100000)
        btc_value  = btc * latest_price
        total      = usdt + btc_value
        pnl_pct    = (total - initial) / initial * 100 if initial else 0
        unreal_pct = ((latest_price - entry) / entry * 100
                      if entry > 0 and btc > 0 else None)
        result.append({
            "agent_id":    aid,
            "status":      p.get("status", "active"),
            "usdt":        round(usdt, 2),
            "btc":         btc,
            "btc_value":   round(btc_value, 2),
            "total":       round(total, 2),
            "initial":     initial,
            "pnl_pct":     round(pnl_pct, 2),
            "entry_price": entry,
            "unreal_pct":  round(unreal_pct, 2) if unreal_pct is not None else None,
            "peak_total":  p.get("peak_total", 0),
            "confidence":  s.get("confidence", 50),
            "mood":        s.get("mood", 0),
            "streak_win":  s.get("streak_win", 0),
            "streak_loss": s.get("streak_loss", 0),
            "btc_price":   latest_price,
        })
    return JSONResponse(result)


@app.get("/api/trades")
def api_trades(limit: int = 100):
    return JSONResponse(query("SELECT * FROM trades ORDER BY id DESC LIMIT ?", (limit,)))


@app.get("/api/timeline")
def api_timeline(limit: int = 50):
    rows = query("SELECT * FROM timeline ORDER BY id DESC LIMIT ?", (limit,))
    events = []
    for r in rows:
        try:
            r["content"] = json.loads(r["content"])
        except Exception:
            pass
        events.append(r)
    return JSONResponse(list(reversed(events)))


@app.get("/api/stats")
def api_stats():
    portfolios = query("SELECT * FROM portfolio WHERE agent_id IN ('agent_a','agent_b','agent_c')")
    if not portfolios:
        return JSONResponse({"error": "データがありません"})

    total_current = sum(p["usdt"] + p["btc"] * 0 for p in portfolios)  # BTCは厥情価格不明のためUSDT分のみ
    # BTC保有分も含めるためトータル取引を最新値で引く
    trades_all = query(
        "SELECT t.* FROM trades t "
        "INNER JOIN (SELECT agent_id, MAX(id) mid FROM trades GROUP BY agent_id) lv "
        "ON t.agent_id=lv.agent_id AND t.id=lv.mid"
    )
    current_total = sum(t["portfolio_total"] for t in trades_all) if trades_all else \
                    sum(p["usdt"] for p in portfolios)

    initial_total = sum(p["initial_usdt"] for p in portfolios)
    total_trades  = query("SELECT COUNT(*) as cnt FROM trades WHERE agent_id IN ('agent_a','agent_b','agent_c')")
    cnt = total_trades[0]["cnt"] if total_trades else 0
    active = any(p["status"] == "active" for p in portfolios)

    return JSONResponse({
        "total_trades": cnt,
        "current_total_usdt": current_total,
        "initial_usdt": initial_total,
        "pnl_pct": (current_total - initial_total) / initial_total * 100 if initial_total else 0,
        "status": "active" if active else "retired",
        "agents": [
            {"agent_id": p["agent_id"], "status": p["status"],
             "usdt": p["usdt"], "btc": p["btc"]}
            for p in portfolios
        ]
    })

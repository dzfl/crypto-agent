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
    return JSONResponse(query("SELECT * FROM portfolio"))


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

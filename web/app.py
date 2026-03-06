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
    portfolio = query("SELECT * FROM portfolio WHERE agent_id = 'agent_a'")
    trades = query("SELECT * FROM trades WHERE agent_id = 'agent_a'")
    if not portfolio:
        return JSONResponse({"error": "データがありません"})
    p = portfolio[0]
    return JSONResponse({
        "total_trades": len(trades),
        "current_total_usdt": p.get("peak_total", 0),
        "initial_usdt": p.get("initial_usdt", 100000),
        "pnl_pct": (
            (p.get("peak_total", p["initial_usdt"]) - p["initial_usdt"])
            / p["initial_usdt"] * 100
        ),
        "status": p.get("status", "active"),
    })

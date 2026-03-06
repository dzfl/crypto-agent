"""
AI自律取引ボット - データベース層
Phase 2: agent_state テーブル・退場処理追加
"""

import json
import sqlite3
from datetime import datetime, timezone, timedelta
from pathlib import Path

JST = timezone(timedelta(hours=9))
DB_PATH = Path("/app/data/crypto_bot.db")


def get_conn():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with get_conn() as conn:
        # ── Phase 2 マイグレーション（既存DBに列追加）──────────
        try:
            conn.execute("ALTER TABLE portfolio ADD COLUMN entry_price REAL DEFAULT 0")
        except Exception:
            pass  # 既に存在する場合はスキップ
        try:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS agent_state (
                    agent_id TEXT PRIMARY KEY,
                    confidence INTEGER DEFAULT 50,
                    mood INTEGER DEFAULT 0,
                    streak_win INTEGER DEFAULT 0,
                    streak_loss INTEGER DEFAULT 0,
                    last_mistake TEXT,
                    updated_at TEXT
                )
            """)
        except Exception:
            pass

        conn.executescript("""
            -- ポートフォリオ
            CREATE TABLE IF NOT EXISTS portfolio (
                agent_id        TEXT PRIMARY KEY,
                usdt            REAL,
                locked_usdt     REAL DEFAULT 0,
                btc             REAL,
                locked_btc      REAL DEFAULT 0,
                initial_usdt    REAL,
                peak_total      REAL,
                entry_price     REAL DEFAULT 0,
                status          TEXT DEFAULT 'active',
                mode            TEXT DEFAULT 'simulation',
                joined_at       TEXT,
                updated_at      TEXT
            );

            -- 取引ログ
            CREATE TABLE IF NOT EXISTS trades (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp       TEXT,
                agent_id        TEXT,
                action          TEXT,
                price           REAL,
                amount_usdt     REAL,
                amount_btc      REAL,
                fee_usdt        REAL,
                confidence      REAL,
                reason          TEXT,
                comment         TEXT,
                portfolio_usdt  REAL,
                portfolio_btc   REAL,
                portfolio_total REAL,
                entry_price     REAL
            );

            -- タイムライン
            CREATE TABLE IF NOT EXISTS timeline (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp   TEXT,
                type        TEXT,
                agent_id    TEXT,
                content     TEXT,
                is_read     INTEGER DEFAULT 0
            );

            -- エージェント感情状態（Phase 2）
            CREATE TABLE IF NOT EXISTS agent_state (
                agent_id        TEXT PRIMARY KEY,
                confidence      INTEGER DEFAULT 50,
                mood            INTEGER DEFAULT 0,
                streak_win      INTEGER DEFAULT 0,
                streak_loss     INTEGER DEFAULT 0,
                last_mistake    TEXT,
                updated_at      TEXT
            );

            -- 退場記録（Phase 2）
            CREATE TABLE IF NOT EXISTS agent_retirements (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                agent_id        TEXT,
                retired_at      TEXT,
                reason          TEXT,
                final_usdt      REAL,
                final_btc       REAL,
                peak_total      REAL,
                total_trades    INTEGER,
                win_rate        REAL,
                last_words      TEXT
            );

            -- 取引所イベントログ
            CREATE TABLE IF NOT EXISTS exchange_events (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp   TEXT,
                event_type  TEXT,
                from_value  TEXT,
                to_value    TEXT,
                reason      TEXT,
                snapshot    TEXT
            );

            -- 友人発言（Phase 3で活性化）
            CREATE TABLE IF NOT EXISTS friend_inputs (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp   TEXT,
                content     TEXT,
                source      TEXT,
                is_read     INTEGER DEFAULT 0
            );

            -- オーナーアナウンス（Phase 4で活性化）
            CREATE TABLE IF NOT EXISTS owner_announcements (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp       TEXT,
                content         TEXT,
                observer_reply  TEXT,
                agent_replies   TEXT,
                is_processed    INTEGER DEFAULT 0
            );
        """)


def now_jst() -> str:
    return datetime.now(JST).strftime("%Y-%m-%dT%H:%M:%S+09:00")


# ─── Portfolio ────────────────────────────────────────────────

def save_portfolio(agent_id, usdt, btc, initial_usdt, peak_total, entry_price=0.0):
    now = now_jst()
    with get_conn() as conn:
        conn.execute("""
            INSERT INTO portfolio
                (agent_id, usdt, btc, initial_usdt, peak_total, entry_price,
                 status, mode, joined_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, 'active', 'simulation', ?, ?)
            ON CONFLICT(agent_id) DO UPDATE SET
                usdt=excluded.usdt,
                btc=excluded.btc,
                peak_total=excluded.peak_total,
                entry_price=excluded.entry_price,
                updated_at=excluded.updated_at
        """, (agent_id, usdt, btc, initial_usdt, peak_total, entry_price, now, now))


def get_portfolio(agent_id) -> dict | None:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM portfolio WHERE agent_id=?", (agent_id,)
        ).fetchone()
    return dict(row) if row else None


def get_all_portfolios() -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM portfolio ORDER BY agent_id"
        ).fetchall()
    return [dict(r) for r in rows]


def retire_agent(agent_id: str, last_words: str,
                 final_usdt: float, final_btc: float, peak_total: float):
    """エージェントを退場状態にする"""
    now = now_jst()
    with get_conn() as conn:
        # portfolioのstatusをretiredに
        conn.execute(
            "UPDATE portfolio SET status='retired', updated_at=? WHERE agent_id=?",
            (now, agent_id)
        )
        # 取引件数・勝率を集計
        trades = conn.execute(
            "SELECT action, portfolio_total, entry_price FROM trades WHERE agent_id=?",
            (agent_id,)
        ).fetchall()
        total_trades = len(trades)
        sells = [t for t in trades if t["action"] == "SELL"]
        win_rate = 0.0
        if sells:
            wins = sum(1 for t in sells
                       if t["portfolio_total"] > (t["entry_price"] or 0))
            win_rate = wins / len(sells)

        conn.execute("""
            INSERT INTO agent_retirements
                (agent_id, retired_at, reason, final_usdt, final_btc,
                 peak_total, total_trades, win_rate, last_words)
            VALUES (?, ?, '退場ライン到達', ?, ?, ?, ?, ?, ?)
        """, (agent_id, now, final_usdt, final_btc,
              peak_total, total_trades, win_rate, last_words))


# ─── Trades ──────────────────────────────────────────────────

def save_trade(agent_id, action, price, amount_usdt, amount_btc, fee_usdt,
               confidence, reason, comment, portfolio_usdt, portfolio_btc,
               portfolio_total, entry_price):
    now = now_jst()
    with get_conn() as conn:
        conn.execute("""
            INSERT INTO trades
                (timestamp, agent_id, action, price, amount_usdt, amount_btc,
                 fee_usdt, confidence, reason, comment,
                 portfolio_usdt, portfolio_btc, portfolio_total, entry_price)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (now, agent_id, action, price, amount_usdt, amount_btc, fee_usdt,
              confidence, reason, comment, portfolio_usdt, portfolio_btc,
              portfolio_total, entry_price))


def get_recent_trades(agent_id, limit=10) -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM trades WHERE agent_id=? ORDER BY id DESC LIMIT ?",
            (agent_id, limit)
        ).fetchall()
    return [dict(r) for r in reversed(rows)]


# ─── Timeline ────────────────────────────────────────────────

def save_timeline(event_type, agent_id, content: dict):
    now = now_jst()
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO timeline (timestamp, type, agent_id, content) VALUES (?, ?, ?, ?)",
            (now, event_type, agent_id,
             json.dumps(content, ensure_ascii=False))
        )


def get_timeline(limit=50) -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM timeline ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
    events = []
    for r in reversed(rows):
        d = dict(r)
        try:
            d["content"] = json.loads(d["content"])
        except Exception:
            pass
        events.append(d)
    return events


# ─── Agent State（感情）──────────────────────────────────────

def save_agent_state(agent_id, confidence, mood,
                     streak_win, streak_loss, last_mistake):
    now = now_jst()
    with get_conn() as conn:
        conn.execute("""
            INSERT INTO agent_state
                (agent_id, confidence, mood, streak_win, streak_loss,
                 last_mistake, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(agent_id) DO UPDATE SET
                confidence=excluded.confidence,
                mood=excluded.mood,
                streak_win=excluded.streak_win,
                streak_loss=excluded.streak_loss,
                last_mistake=excluded.last_mistake,
                updated_at=excluded.updated_at
        """, (agent_id, confidence, mood,
              streak_win, streak_loss, last_mistake, now))


def get_agent_state(agent_id) -> dict:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM agent_state WHERE agent_id=?", (agent_id,)
        ).fetchone()
    if row:
        return dict(row)
    return {
        "agent_id": agent_id,
        "confidence": 50,
        "mood": 0,
        "streak_win": 0,
        "streak_loss": 0,
        "last_mistake": None,
    }


def get_all_agent_states() -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute("SELECT * FROM agent_state").fetchall()
    return [dict(r) for r in rows]

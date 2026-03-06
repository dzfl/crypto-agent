"""
bot/logger.py - 軽量構造化ログ
- vault/logs/YYYY-MM-DD.jsonl にJSON Lines形式で追記
- 記録対象: LLM生出力・パースエラー・サイクル開始終了・例外
- ローテーション: 起動時に7日超 or 10MB超のファイルを削除
- Resilio Sync経由でWindowsのObsidianから読める
"""

import json
import os
from datetime import datetime, timezone, timedelta
from pathlib import Path

JST = timezone(timedelta(hours=9))
LOG_DIR = Path("/app/vault/logs")
MAX_DAYS = 7
MAX_BYTES = 10 * 1024 * 1024  # 10MB


def _now() -> str:
    return datetime.now(JST).strftime("%Y-%m-%dT%H:%M:%S+09:00")


def _today() -> str:
    return datetime.now(JST).strftime("%Y-%m-%d")


def _log_path() -> Path:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    return LOG_DIR / f"{_today()}.jsonl"


def _write(record: dict):
    """1レコードをJSONL形式で追記"""
    try:
        with _log_path().open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
    except Exception as e:
        print(f"  [logger] 書き込み失敗: {e}")


def rotate():
    """起動時に呼ぶ。古いログ・肥大化ログを削除"""
    if not LOG_DIR.exists():
        return
    cutoff = datetime.now(JST) - timedelta(days=MAX_DAYS)
    removed = []
    for f in LOG_DIR.glob("*.jsonl"):
        try:
            # ファイル名から日付判定
            file_date = datetime.strptime(f.stem, "%Y-%m-%d").replace(tzinfo=JST)
            if file_date < cutoff or f.stat().st_size > MAX_BYTES:
                f.unlink()
                removed.append(f.name)
        except (ValueError, OSError):
            pass
    if removed:
        print(f"  [logger] ローテーション: {removed} を削除")


# ─── 公開API ─────────────────────────────────────────────────

def log_cycle_start(market_data: dict):
    _write({
        "ts": _now(), "event": "cycle_start",
        "price": market_data.get("price"),
        "rsi": market_data.get("rsi_14"),
        "bb_position": market_data.get("bb_position"),
        "ma_trend": market_data.get("ma_trend"),
        "change_24h": market_data.get("change_24h_pct"),
    })


def log_cycle_end(decisions: list):
    _write({
        "ts": _now(), "event": "cycle_end",
        "decisions": [
            {"agent": d.get("agent_id"), "action": d.get("action"),
             "confidence": d.get("confidence")}
            for d in decisions
        ],
    })


def log_llm_request(agent_id: str, prompt_head: str, system_head: str):
    """LLMへのリクエスト（プロンプト冒頭200字のみ記録）"""
    _write({
        "ts": _now(), "event": "llm_request", "agent": agent_id,
        "prompt_head": prompt_head[:200],
        "system_head": system_head[:100],
    })


def log_llm_response(agent_id: str, raw: str, parsed: dict | None, error: str | None):
    """LLMの生レスポンスとパース結果を記録"""
    _write({
        "ts": _now(), "event": "llm_response", "agent": agent_id,
        "raw_len": len(raw),
        "raw_tail": raw[-300:],          # 末尾300字（JSONが壊れやすい部分）
        "raw_head": raw[:200],           # 冒頭200字
        "parsed_ok": parsed is not None,
        "parsed_action": parsed.get("action") if parsed else None,
        "error": error,
    })


def log_error(agent_id: str, context: str, error: str, detail: str = ""):
    _write({
        "ts": _now(), "event": "error", "agent": agent_id,
        "context": context, "error": error, "detail": detail[:500],
    })


def log_trade(agent_id: str, action: str, price: float,
              confidence: float, reason: str):
    _write({
        "ts": _now(), "event": "trade", "agent": agent_id,
        "action": action, "price": price,
        "confidence": confidence, "reason": reason[:100],
    })


def log_system(event: str, detail: str = ""):
    _write({"ts": _now(), "event": f"system_{event}", "detail": detail[:200]})

"""
PlayerAgent - 取引を行うエージェント（A / B / C）
- 感情システム（confidence / mood / streak）を持ち DBに永続化
- 退場ライン（初期資金の10%）に達したら取引停止・最後の一言を残す
- 損切りライン到達で強制SELL
- ハードガード：保有額以上の発注は物理的に不可能
"""

import re
from .base_agent import BaseAgent
from exchange.simulator_client import SimulatorClient
from memory import (
    save_portfolio, get_portfolio,
    save_trade, get_recent_trades,
    save_timeline,
    save_agent_state, get_agent_state,
    retire_agent,
)

# ────────────────────────────────────────────────────────────
# LLM へ渡すシステムプロンプト
# ────────────────────────────────────────────────────────────
JUDGE_SYSTEM = """
あなたは仮想通貨取引AIエージェントです。
以下のルールを必ず守ってください：

1. 現物取引のみ。レバレッジ・信用取引・空売りは一切禁止。
2. 手持ちのUSDTでBTCを買う、または手持ちのBTCをUSDTに売る。それだけ。
3. 判断はBUY・SELL・HOLDの3択。
4. 回答は必ずJSONのみで返してください。Markdownのコードブロック（```）は使わない。
5. 各フィールドの文字列値に改行を含めない。

必ず以下の形式のJSONのみを返してください：
{"action": "HOLD", "confidence": 0.5, "reason": "理由", "risk_level": "MEDIUM", "comment": "一言", "emotion_note": ""}

actionはBUY/SELL/HOLDのいずれか。confidenceは0.0〜1.0の数値。
"""

RETIREMENT_SYSTEM = """
あなたは仮想通貨取引AIエージェントです。
取引シミュレーションで資金をほぼ失い、退場することになりました。
最後の一言を日本語で50字以内で述べてください。テキストのみ。
"""


class PlayerAgent(BaseAgent):

    RETIREMENT_LINE = 0.10   # 初期資金の10%を下回ったら退場

    def __init__(self, agent_id: str, initial_usdt: float,
                 stop_loss_pct: float = 0.05, trade_ratio: float = 0.20):
        super().__init__(agent_id)
        self.initial_usdt = initial_usdt
        self.stop_loss_pct = stop_loss_pct
        self.trade_ratio = trade_ratio

        self.exchange = SimulatorClient(initial_usdt=initial_usdt)

        # DB からポートフォリオを復元（Docker 再起動対応）
        saved = get_portfolio(agent_id)
        if saved:
            self.exchange.usdt = saved["usdt"]
            self.exchange.btc = saved["btc"]
            self.entry_price = float(saved.get("entry_price") or 0.0)
        else:
            self.entry_price = 0.0
            save_portfolio(agent_id, self.exchange.usdt, self.exchange.btc,
                           initial_usdt, initial_usdt, self.entry_price)

        # 感情状態を復元
        state = get_agent_state(agent_id)
        self.confidence: int = state.get("confidence", 50)
        self.mood: int = state.get("mood", 0)
        self.streak_win: int = state.get("streak_win", 0)
        self.streak_loss: int = state.get("streak_loss", 0)
        self.last_mistake: str | None = state.get("last_mistake")

    # ─── プロパティ ──────────────────────────────────────────

    @property
    def is_active(self) -> bool:
        p = get_portfolio(self.agent_id)
        return p is None or p.get("status", "active") == "active"

    # ─── プロンプト構築 ──────────────────────────────────────

    def _build_prompt(self, analyst_context: str) -> str:
        persona = self.load_persona()
        bal = self.exchange.get_balance()
        recent = get_recent_trades(self.agent_id, limit=5)

        if recent:
            trades_text = "\n".join(
                f"  {t['timestamp'][:16]}  {t['action']:4s}  "
                f"${t['price']:>10,.0f}  →  合計 ${t['portfolio_total']:>10,.0f}"
                for t in recent
            )
        else:
            trades_text = "  （まだ取引履歴がありません）"

        mood_label = (
            "絶好調" if self.mood > 60 else
            "好調" if self.mood > 20 else
            "普通" if self.mood >= -20 else
            "落ち込み気味" if self.mood >= -60 else
            "最悪"
        )
        mistake_note = (
            f"\n直近のミス: {self.last_mistake}" if self.last_mistake else ""
        )

        return f"""{persona}

【現在の保有残高】
USDT  : ${bal['usdt']:>12,.2f}
BTC   : {bal['btc']:.8f}
合計  : ${bal['total_usdt']:>12,.2f}

【感情状態】
自信値: {self.confidence}/100　感情: {self.mood}/100（{mood_label}）
連勝: {self.streak_win}回 / 連敗: {self.streak_loss}回{mistake_note}

【直近の取引履歴（最大5件）】
{trades_text}

{analyst_context}

上記を分析し、今すぐ BUY・SELL・HOLD のどれかを判断してください。
JSONのみで返してください。""".strip()

    # ─── メインサイクル ──────────────────────────────────────

    def run_cycle(self, analyst_context: str, market_data: dict) -> dict:
        """
        1サイクルを実行する。
        戻り値は判断結果 dict（agent_manager が集約して相互作用に使う）。
        """
        price = market_data["price"]
        self.exchange.set_price(price)

        # 退場チェック
        bal = self.exchange.get_balance()
        if bal["total_usdt"] < self.initial_usdt * self.RETIREMENT_LINE:
            return self._handle_retirement(price)

        # 損切りチェック
        if self.exchange.check_stop_loss(self.entry_price, self.stop_loss_pct):
            return self._force_sell(price, "損切りライン到達",
                                    "損切り実行。記録に残す。", 1.0)

        # LLM 判断
        prompt = self._build_prompt(analyst_context)
        try:
            from logger import log_llm_request, log_llm_response, log_error
            log_llm_request(self.agent_id, prompt, JUDGE_SYSTEM)
            raw = self.llm.generate(prompt, system=JUDGE_SYSTEM)
            decision = self.llm.extract_json(raw)
            log_llm_response(self.agent_id, raw, decision, None)
        except Exception as e:
            log_llm_response(self.agent_id, raw if 'raw' in dir() else "", None, str(e))
            log_error(self.agent_id, "llm_judge", str(e))
            print(f"  [{self.agent_id}] LLM エラー: {e}")
            decision = {
                "action": "HOLD", "confidence": 0.0,
                "reason": f"LLM エラー（{e}）のため HOLD",
                "risk_level": "LOW",
                "comment": "…少し待ちます。",
                "emotion_note": "",
            }

        action = decision.get("action", "HOLD").upper()
        confidence = float(decision.get("confidence", 0.5))
        reason = decision.get("reason", "")
        comment = decision.get("comment", "")
        emotion_note = decision.get("emotion_note", "")
        risk_level = decision.get("risk_level", "MEDIUM")

        is_win: bool | None = None

        # 取引実行
        if action == "BUY" and self.exchange.usdt > 1.0:
            amount = self.exchange.usdt * self.trade_ratio
            result = self.exchange.buy_market("BTCUSDT", amount)
            if result["status"] == "filled":
                self.entry_price = price
        elif action == "SELL" and self.exchange.btc > 0:
            is_win = (self.entry_price > 0 and price > self.entry_price)
            pnl_pct = ((price - self.entry_price) / self.entry_price * 100
                       if self.entry_price > 0 else 0)
            result = self.exchange.sell_market("BTCUSDT", self.exchange.btc)
            if result["status"] == "filled":
                self.entry_price = 0.0
        else:
            action = "HOLD"
            result = {"status": "hold",
                      "amount_usdt": 0, "amount_btc": 0, "fee_usdt": 0}

        # 感情更新（SELL 時のみ勝敗が確定）
        if action == "SELL" and is_win is not None:
            self._update_emotion(is_win=is_win, price=price, pnl_pct=pnl_pct)

        bal_after = self.exchange.get_balance()

        # 永続化
        p = get_portfolio(self.agent_id)
        peak = max(bal_after["total_usdt"],
                   float(p.get("peak_total") or 0) if p else 0)
        save_portfolio(self.agent_id, bal_after["usdt"], bal_after["btc"],
                       self.initial_usdt, peak, self.entry_price)
        save_trade(
            self.agent_id, action, price,
            result.get("amount_usdt", 0), result.get("amount_btc", 0),
            result.get("fee_usdt", 0),
            confidence, reason, comment,
            bal_after["usdt"], bal_after["btc"], bal_after["total_usdt"],
            self.entry_price,
        )
        save_timeline("trade", self.agent_id, {
            "action": action, "price": price,
            "confidence": confidence, "reason": reason,
            "comment": comment, "emotion_note": emotion_note,
            "risk_level": risk_level,
            "portfolio_total": bal_after["total_usdt"],
        })

        print(f"  [{self.agent_id}] {action:4s} | "
              f"${price:>10,.0f} | 合計 ${bal_after['total_usdt']:>10,.0f} | "
              f"{reason[:40]}")

        return {
            "agent_id": self.agent_id, "action": action, "price": price,
            "confidence": confidence, "reason": reason, "comment": comment,
            "emotion_note": emotion_note, "balance": bal_after,
        }

    # ─── 感情更新 ────────────────────────────────────────────

    def _update_emotion(self, is_win: bool, price: float = 0, pnl_pct: float = 0):
        if is_win:
            self.confidence = min(100, self.confidence + 5)
            self.mood = min(100, self.mood + 15)
            self.streak_win += 1
            self.streak_loss = 0
            if self.streak_win >= 3:          # 3連勝ボーナス
                self.confidence = min(100, self.confidence + 15)
                self.mood = min(100, self.mood + 30)
            if pnl_pct >= 10:                 # 大勝（+10%超）
                self.confidence = min(100, self.confidence + 20)
                self.mood = min(100, self.mood + 40)
        else:
            self.confidence = max(0, self.confidence - 10)
            self.mood = max(-100, self.mood - 20)
            self.streak_loss += 1
            self.streak_win = 0
            self.last_mistake = f"${price:,.0f} 付近で損失"
            if self.streak_loss >= 3:         # 3連敗ペナルティ
                self.confidence = max(0, self.confidence - 20)
                self.mood = max(-100, self.mood - 30)
            if pnl_pct <= -10:               # 大敗（-10%超）
                self.confidence = max(0, self.confidence - 30)
                self.mood = max(-100, self.mood - 40)

        save_agent_state(self.agent_id, self.confidence, self.mood,
                         self.streak_win, self.streak_loss, self.last_mistake)

    # ─── 強制 SELL（損切り）────────────────────────────────

    def _force_sell(self, price: float, reason: str,
                    comment: str, confidence: float) -> dict:
        result = self.exchange.sell_market("BTCUSDT", self.exchange.btc)
        self._update_emotion(is_win=False, price=price)
        self.entry_price = 0.0
        bal = self.exchange.get_balance()
        p = get_portfolio(self.agent_id)
        peak = max(bal["total_usdt"], float(p.get("peak_total") or 0) if p else 0)
        save_portfolio(self.agent_id, bal["usdt"], bal["btc"],
                       self.initial_usdt, peak, self.entry_price)
        save_trade(self.agent_id, "SELL", price,
                   result.get("amount_usdt", 0), result.get("amount_btc", 0),
                   result.get("fee_usdt", 0),
                   confidence, reason, comment,
                   bal["usdt"], bal["btc"], bal["total_usdt"], 0.0)
        save_timeline("trade", self.agent_id, {
            "action": "SELL", "price": price, "confidence": confidence,
            "reason": reason, "comment": comment,
            "portfolio_total": bal["total_usdt"],
        })
        return {"agent_id": self.agent_id, "action": "SELL", "price": price,
                "confidence": confidence, "reason": reason, "comment": comment,
                "emotion_note": "", "balance": bal}

    # ─── memory_core.md 書き込み ──────────────────────────────

    def _write_retirement_memory(self, last_words: str,
                                  final_total: float, peak_total: float):
        from datetime import datetime, timezone, timedelta
        from pathlib import Path
        JST = timezone(timedelta(hours=9))
        now = datetime.now(JST).strftime("%Y-%m-%d %H:%M")
        path = Path(f"/app/vault/agents/{self.agent_id}/memory_core.md")
        path.parent.mkdir(parents=True, exist_ok=True)
        entry = (
            f"\n## {now} 退場記録\n"
            f"- 退場時残高: ${final_total:,.2f} "
            f"/ 最高峰: ${peak_total:,.2f}\n"
            f"- 初期資金比: {final_total / self.initial_usdt * 100:.1f}%\n"
            f"- 最後の一言: {last_words}\n"
            f"- 連勝: {self.streak_win}回 / 連敗: {self.streak_loss}回\n"
        )
        try:
            with path.open("a", encoding="utf-8") as f:
                f.write(entry)
        except Exception as e:
            print(f"  [{self.agent_id}] memory_core.md 書き込み失敗: {e}")

    # ─── 退場処理 ────────────────────────────────────────────

    def _handle_retirement(self, price: float) -> dict:
        bal = self.exchange.get_balance()

        # LLM に最後の一言を生成させる
        persona = self.load_persona()
        prompt = (
            f"{persona}\n\n"
            f"あなたは今、取引シミュレーションで資金をほぼ失い退場します。\n"
            f"初期資金の10%を下回りました。現在の残高: ${bal['total_usdt']:,.2f}\n"
            f"最後の一言を日本語で50字以内で述べてください。テキストのみ。"
        )
        try:
            raw = self.llm.generate(prompt, system=RETIREMENT_SYSTEM)
            last_words = re.sub(r'<think>.*?</think>', '', raw,
                                flags=re.DOTALL).strip()[:50]
        except Exception:
            last_words = "…負けた。"

        # 保有 BTC を全売却
        if self.exchange.btc > 0:
            self.exchange.sell_market("BTCUSDT", self.exchange.btc)
        bal = self.exchange.get_balance()

        # 退場記録
        p = get_portfolio(self.agent_id)
        peak = float(p.get("peak_total") or 0) if p else 0
        retire_agent(self.agent_id, last_words,
                     bal["total_usdt"], bal["btc"], peak)

        # memory_core.md に敗北記録を追記
        self._write_retirement_memory(last_words, bal["total_usdt"], peak)

        save_timeline("system", self.agent_id, {
            "event": "retirement",
            "comment": f"💀 {self.agent_id} が退場。最後の一言: {last_words}",
            "final_total": bal["total_usdt"],
        })
        print(f"  [{self.agent_id}] 💀 退場。最後の一言: {last_words}")

        return {
            "agent_id": self.agent_id, "action": "RETIRED",
            "price": price, "confidence": 0.0,
            "reason": "退場ライン到達",
            "comment": last_words, "emotion_note": "",
            "balance": bal,
        }

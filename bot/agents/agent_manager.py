"""
AgentManager - 全エージェントを統括するオーケストレーター

サイクルの流れ:
  1. Analyst  → 共通コンテキスト生成
  2. Players  → 独立して並行判断（共通コンテキストのみ参照）
  3. 相互作用 → 判断が割れた場合に会話を生成してタイムラインに保存
  4. Observer → 条件トリガーでコメント
  5. Observer → 連勝・連敗をチェックしてコメント（閾値: 3）
"""

import json
import os
import re

from .analyst_agent import AnalystAgent
from .player_agent import PlayerAgent
from .observer_agent import ObserverAgent
from memory import save_timeline

INTERACTION_SYSTEM = """
あなたは複数の取引エージェント間の短い会話を生成するアシスタントです。
各エージェントのキャラクターに合わせた日本語のやり取りを生成してください。
会話は 2〜4 ターン、各発言は 40 字以内。
以下の JSON 配列のみで返してください：
[{"agent_id": "agent_a", "message": "..."}, ...]
"""

# Player ごとの設定（損切り・取引サイズ）
PLAYER_CONFIGS = {
    "agent_a": {"stop_loss_pct": 0.05, "trade_ratio": 0.20},
    "agent_b": {"stop_loss_pct": 0.08, "trade_ratio": 0.15},
    "agent_c": {"stop_loss_pct": 0.10, "trade_ratio": 0.25},
}


class AgentManager:

    def __init__(self, initial_usdt: float = 100_000.0):
        self.initial_usdt = initial_usdt

        self.analyst = AnalystAgent()

        self.players: dict[str, PlayerAgent] = {
            aid: PlayerAgent(agent_id=aid, initial_usdt=initial_usdt, **cfg)
            for aid, cfg in PLAYER_CONFIGS.items()
        }

        self.observer = ObserverAgent()

    # ─── 起動アナウンス ──────────────────────────────────────

    def startup(self) -> str:
        return self.observer.comment_on_startup()

    # ─── メインサイクル ──────────────────────────────────────

    def run_cycle(self, market_data: dict, market_text: str) -> dict:
        """
        1 サイクルを実行。
        戻り値: {"analyst_context", "decisions", "interaction", "observer_comment"}
        """
        # ── Step 1: Analyst が共通コンテキストを生成 ──────────
        analyst_context = self.analyst.build_context(market_data, market_text)

        # ── Step 2: 各 Player が独立して判断 ──────────────────
        decisions: list[dict] = []
        active = {aid: p for aid, p in self.players.items() if p.is_active}

        for agent_id, player in active.items():
            result = player.run_cycle(analyst_context, market_data)
            decisions.append(result)

        # ── Step 3: 判断が割れたらエージェント間の会話を生成 ──
        interaction = []
        valid_actions = [d["action"] for d in decisions
                         if d["action"] not in ("RETIRED", "HOLD")]
        if len(set(d["action"] for d in decisions
                   if d["action"] != "RETIRED")) > 1 and len(decisions) >= 2:
            interaction = self._generate_interaction(decisions, market_data)
            if interaction:
                save_timeline("interaction", "system", {
                    "messages": interaction,
                    "summary": {d["agent_id"]: d["action"] for d in decisions},
                })

        # ── Step 4: Observer が全体にコメント ─────────────────
        obs_comment = self.observer.comment_on_decisions(decisions, market_data)

        # ── Step 5: 退場・連勝連敗チェック ────────────────────
        for d in decisions:
            if d["action"] == "RETIRED":
                self.observer.comment_on_retirement(
                    d["agent_id"], d.get("comment", ""))

        for agent_id, player in self.players.items():
            if player.streak_win >= 3:
                self.observer.comment_on_streak(agent_id, "win", player.streak_win)
            elif player.streak_loss >= 3:
                self.observer.comment_on_streak(agent_id, "loss", player.streak_loss)

        return {
            "analyst_context": analyst_context,
            "decisions": decisions,
            "interaction": interaction,
            "observer_comment": obs_comment,
        }

    # ─── エージェント間の会話生成 ────────────────────────────

    def _generate_interaction(self, decisions: list, market_data: dict) -> list:
        """判断が割れた時のキャラクター間やり取りを LLM で生成"""
        llm = self.analyst.llm   # 共用で使い回す

        decision_text = "\n".join(
            f"- {d['agent_id']}: {d['action']}（{d.get('reason','')[:40]}）"
            for d in decisions if d["action"] != "RETIRED"
        )

        # ペルソナの冒頭 200 字だけ取り込む（プロンプト節約）
        persona_summary = "\n".join(
            f"{aid}: {self.players[aid].load_persona()[:200]}"
            for aid in PLAYER_CONFIGS
            if aid in self.players
        )

        prompt = (
            f"以下の 3 体が異なる判断をしました。\n"
            f"各エージェントのキャラクターに合った短い会話を生成してください。\n\n"
            f"【判断結果】\n{decision_text}\n\n"
            f"【性格（冒頭のみ）】\n{persona_summary}\n\n"
            f"【BTC 価格】 ${market_data['price']:,.0f}\n\n"
            "JSON 配列のみで返してください。"
        )

        try:
            raw = llm.generate(prompt, system=INTERACTION_SYSTEM)
            raw = re.sub(r'<think>.*?</think>', '', raw, flags=re.DOTALL)
            match = re.search(r'\[.*\]', raw, re.DOTALL)
            if match:
                messages = json.loads(match.group())
                for m in messages:
                    print(f"  [{m.get('agent_id','?')}] 💬 {m.get('message','')}")
                return messages
        except Exception as e:
            print(f"  [interaction] 生成エラー: {e}")
        return []

    # ─── 状態取得ヘルパー ────────────────────────────────────

    def get_status(self) -> dict:
        """ダッシュボード・ログ用のスナップショット"""
        from memory import get_all_portfolios, get_all_agent_states
        return {
            "portfolios": get_all_portfolios(),
            "states": get_all_agent_states(),
            "active_players": [aid for aid, p in self.players.items() if p.is_active],
        }

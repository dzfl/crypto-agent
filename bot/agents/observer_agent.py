"""
ObserverAgent - 司会者・実況担当（取引しない）
- 毒舌だが愛のある解説者
- 低頻度で登場（だからこそ重みがある）
- 同一トリガーへの反応は 1 サイクルに 1 回まで
"""

import re
from .base_agent import BaseAgent
from memory import save_timeline

OBSERVER_SYSTEM = """
あなたは Observer（観測者・司会者）です。
取引エージェントたちの行動を毒舌だが愛のある視点で実況します。
取引は一切行いません。

発言のスタイル：
- 短め・重み・皮肉込み（50字以内を目安）
- テキストのみ返してください。JSON や Markdown は不要。
"""


class ObserverAgent(BaseAgent):

    def __init__(self):
        super().__init__("observer")

    def _generate(self, prompt: str) -> str:
        """LLM を呼び出し、テキストのみ返す（エラー時はデフォルト文言）"""
        try:
            raw = self.llm.generate(prompt, system=OBSERVER_SYSTEM)
            text = re.sub(r'<think>.*?</think>', '', raw, flags=re.DOTALL).strip()
            return text[:100]
        except Exception as e:
            print(f"  [observer] LLM エラー: {e}")
            return "…（沈黙）"

    def _save_and_print(self, event: str, comment: str, extra: dict = None):
        payload = {"event": event, "comment": comment}
        if extra:
            payload.update(extra)
        save_timeline("observer", "observer", payload)
        print(f"  [observer] 🎙️  {comment}")

    # ─── 起動時コメント ──────────────────────────────────────

    def comment_on_startup(self) -> str:
        persona = self.load_persona()
        prompt = (
            f"{persona}\n\n"
            "取引シミュレーションが起動しました。"
            "3体のエージェントが参加します。観測者として一言どうぞ。50字以内。"
        )
        comment = self._generate(prompt)
        self._save_and_print("startup", comment)
        return comment

    # ─── 判断コメント（条件トリガー）────────────────────────

    def comment_on_decisions(self, decisions: list, market_data: dict) -> str | None:
        """全員の判断を見てトリガー条件に合えばコメント"""
        valid = [d for d in decisions if d.get("action") not in ("RETIRED",)]
        if not valid:
            return None

        actions = [d["action"] for d in valid]
        summary = "  /  ".join(f"{d['agent_id']}={d['action']}" for d in valid)
        price = market_data.get("price", 0)

        # トリガー判定
        if all(a == "HOLD" for a in actions):
            trigger_desc = f"全員が HOLD を選択: {summary}"
        elif len(set(actions)) == 1:
            trigger_desc = f"全員が同じ判断: {summary}"
        elif len(set(actions)) == len(actions):
            trigger_desc = f"全員の判断が見事に割れた: {summary}"
        else:
            return None   # 特筆すべき状況でなければコメントしない

        persona = self.load_persona()
        prompt = (
            f"{persona}\n\n"
            f"今サイクルの状況: {trigger_desc}\n"
            f"BTC 価格: ${price:,.0f}\n"
            "観測者として一言どうぞ。50字以内。"
        )
        comment = self._generate(prompt)
        self._save_and_print("decisions", comment,
                             {"trigger": trigger_desc, "summary": summary})
        return comment

    # ─── 退場コメント ────────────────────────────────────────

    def comment_on_retirement(self, agent_id: str, last_words: str) -> str:
        persona = self.load_persona()
        prompt = (
            f"{persona}\n\n"
            f"エージェント {agent_id} が資金を使い果たして退場しました。\n"
            f"最後の一言: 「{last_words}」\n"
            "観測者として一言どうぞ。50字以内。"
        )
        comment = self._generate(prompt)
        self._save_and_print("retirement", comment, {"agent_id": agent_id})
        return comment

    # ─── 連勝 / 連敗コメント ────────────────────────────────

    def comment_on_streak(self, agent_id: str, streak_type: str,
                          streak_count: int) -> str:
        """streak_type: 'win' or 'loss'"""
        persona = self.load_persona()
        label = "連勝" if streak_type == "win" else "連敗"
        prompt = (
            f"{persona}\n\n"
            f"エージェント {agent_id} が {streak_count} {label} 中です。\n"
            "観測者として一言どうぞ。50字以内。"
        )
        comment = self._generate(prompt)
        self._save_and_print(f"streak_{streak_type}", comment,
                             {"agent_id": agent_id, "count": streak_count})
        return comment

"""
AnalystAgent - 情報収集・共通コンテキスト生成担当
- 取引は行わない
- 市場データを整理して全 Player に配布する「Analyst レポート」を生成
- Phase 3 でニュース・Fear&Greed・Tavily 検索が追加される
"""

from datetime import datetime, timezone, timedelta

from .base_agent import BaseAgent
from memory import save_timeline

JST = timezone(timedelta(hours=9))


class AnalystAgent(BaseAgent):

    def __init__(self):
        super().__init__("analyst")

    def build_context(self, market_data: dict, market_text: str) -> str:
        """
        市場データから全 Player 共通の Analyst レポートを生成して返す。
        Phase 2 ではテクニカル情報のみ。
        Phase 3 でニュース・センチメント・追加検索が追加される。
        """
        now = datetime.now(JST).strftime("%Y-%m-%d %H:%M")
        price = market_data["price"]
        rsi = market_data.get("rsi_14", "-")
        bb_pos = market_data.get("bb_position", "-")
        ma_trend = market_data.get("ma_trend", "-")
        change = market_data.get("change_24h_pct", 0)

        # 簡易テクニカルスコア（-1.0 〜 +1.0）
        score = self._calc_technical_score(market_data)
        score_label = (
            "強気" if score > 0.3 else
            "やや強気" if score > 0.0 else
            "やや弱気" if score > -0.3 else
            "弱気"
        )

        context = f"""【Analyst レポート  {now}】

■ 総合スコア: {score:+.2f}（{score_label}）
  テクニカル  : {score:+.2f}
  ニュース    : 未取得（Phase 3 で実装）
  センチメント: 未取得（Phase 3 で実装）

■ 市場データ
{market_text}

■ 補足メモ
  24h 変動: {change:+.2f}%
  BB 位置 : {bb_pos}
  MA 傾向 : {ma_trend}
  RSI(14) : {rsi}
  ※ Phase 3 でニュース・Fear&Greed・自律追加検索が追加されます。"""

        save_timeline("analyst", "analyst", {
            "score": score,
            "score_label": score_label,
            "price": price,
            "rsi": rsi,
        })

        return context

    # ─── テクニカルスコア（参考値）─────────────────────────

    def _calc_technical_score(self, d: dict) -> float:
        """
        テクニカル指標から -1.0〜+1.0 のスコアを返す。
        あくまでも参考値。最終判断は各 Player の LLM に委ねる。
        """
        score = 0.0
        weights = 0.0

        rsi = d.get("rsi_14")
        if rsi is not None:
            rsi = float(rsi)
            if rsi < 30:
                score += 0.6 * 1.0      # 売られすぎ → 買いシグナル
            elif rsi > 70:
                score += 0.6 * -1.0     # 買われすぎ → 売りシグナル
            else:
                score += 0.6 * ((50 - rsi) / 50)  # 中立付近
            weights += 0.6

        ma7 = d.get("ma_7")
        ma25 = d.get("ma_25")
        if ma7 and ma25 and ma25 != 0:
            ratio = (ma7 - ma25) / ma25
            score += 0.4 * max(-1.0, min(1.0, ratio * 50))
            weights += 0.4

        return round(score / weights, 3) if weights > 0 else 0.0

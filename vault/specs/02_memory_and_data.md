# AI自律取引ボット 仕様書
## 02 - 記憶・情報収集・LLM設計

---

## 記憶の3層構造

```
【短期記憶】毎サイクルのプロンプト内に直接注入・1サイクルで消える
  - 直近5〜10回の取引ログ（action・price・reason）
  - 今サイクルの市場データ
  - 今サイクルの友人発言（揮発性）
  - オーナーアナウンスの未反映分

【中期記憶】SQLiteに保存・週1回LLMが圧縮
  - 直近30日の取引サマリー
  - 重要イベントのハイライト

【長期記憶】vault/agents/{id}/memory_core.md
  - 圧縮済みの学習内容
  - 失敗パターンの記録
  - Obsidianで閲覧・編集可能
```

---

## 情報収集システム

### 共有ソース（全エージェントが読む）

| ソース | URL/API | 種別 | 更新頻度 |
|---|---|---|---|
| Binance価格 | api.binance.com | 価格・テクニカル | 毎サイクル |
| CryptoPanic RSS | cryptopanic.com/news/rss/ | ニュース | 毎サイクル |
| Fear & Greed Index | api.alternative.me/fng/ | 市場感情 | 毎サイクル |

### Analystの共通コンテキスト出力フォーマット

```
【Analystレポート YYYY-MM-DD HH:MM】

■ 総合スコア: +0.42（強気寄り）
  テクニカル  : +0.60
  ニュース    : +0.30
  センチメント: +0.20

■ 市場データ
  {market_data_text}

■ ニューススコア詳細
  [regulation/+0.85/high]   SECがビットコインETFを承認
  [macro_economy/+0.20/med] FRB議事録・利上げ一時停止示唆
  [general/-0.10/low]       一部取引所で出来高低下

■ 市場感情
  Fear&Greed: 28（恐怖）

■ 追加検索結果（あれば）
  {search_results}

■ 友人発言の解釈（あれば）
  {friend_input_summary}
```

---

## プロンプトテンプレート（毎サイクルの判断依頼）

```
あなたは {name}（{personality_summary}）です。
以下のAnalystレポートと個人情報をもとに、BTC/USDTの売買判断をしてください。

【あなたのキャラクターと重みづけ】
{persona_content}

【現在の感情状態】
自信値: {confidence}/100
感情値: {mood}/100
{last_mistake_note}

【過去の記憶】
{memory_summary}

【直近の取引履歴（5件）】
{recent_trades}

【Analystレポート（共通情報）】
{analyst_context}

【他Playerの判断】（参考）
{other_agents_actions}

【オーナーアナウンス】（未反映のものがあれば）
{owner_announcements}

以下のJSONのみで返してください：
{json_format}
```

### LLM判断のJSON出力フォーマット

```json
{
  "action": "BUY | SELL | HOLD",
  "confidence": 0.0,
  "reason": "判断理由（日本語・100字以内）",
  "risk_level": "LOW | MEDIUM | HIGH",
  "comment": "タイムライン表示用のキャラクター発言（日本語・50字以内）",
  "emotion_note": "感情の滲み（任意・日本語・30字以内）"
}
```

---

## URL処理（全入力経路共通）

オーナーの発言・友人発言にURLが含まれる場合、ボット側でコンテンツを取得してからLLMに渡す。

```python
import re, requests
from bs4 import BeautifulSoup

def fetch_url_content(url: str, max_chars: int = 2000) -> str:
    try:
        resp = requests.get(url, timeout=10, headers={"User-Agent": "Mozilla/5.0"})
        soup = BeautifulSoup(resp.text, "html.parser")
        for tag in soup(["script", "style"]):
            tag.decompose()
        return soup.get_text(separator=" ", strip=True)[:max_chars]
    except Exception:
        return None
```

| ケース | 対応 |
|---|---|
| 通常のニュース記事・ブログ | 先頭2000文字を取得して使用 |
| Twitter / X | ログイン必須 → 「取得不可」をTelegramに返信 |
| YouTube | タイトルと概要のみ取得 |
| タイムアウト・その他エラー | 「URL取得失敗」として発言テキストのみ渡す |

---

## 自律的な追加検索

- 1サイクルあたり最大3クエリ
- 検索結果は各500文字でカット
- 2段階目の連鎖検索は行わない（暴走防止）

```json
{
  "sufficient": false,
  "search_queries": ["クエリ1", "クエリ2"]
}
```

---

## テクニカル指標

| 指標 | 期間 | 計算 |
|---|---|---|
| RSI | 14 | 標準RSI |
| MA（短期） | 7 | 単純移動平均 |
| MA（長期） | 25 | 単純移動平均 |
| ボリンジャーバンド | 20・2σ | 標準偏差±2倍 |

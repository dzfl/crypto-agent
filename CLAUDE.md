# CLAUDE.md - AI自律取引ボット プロジェクト引き継ぎ書

このファイルをチャット冒頭に渡すことで、前回までの設計・仕様・方針を復元する。
実装を続ける際は「このファイルを読んで、〇〇を実装してください」と指示すること。

---

## プロジェクト概要

ローカルLLM（Ollama）を使った自律型仮想通貨取引シミュレーションボット。
複数のAIエージェントが情報収集・思考・判断・仮想取引を自律的に行う。
**現在はシミュレーションのみ。実資金は使用しない。**

詳細仕様は `vault/specs/` 以下の6ファイルを参照。

---

## 取引対象・ステージ制

**現在**：BTC/USDT のみ（Binance公開API・APIキー不要）

**将来（Phase 7〜）**：ステージ制を導入。取引対象をゲームの「ステージ」として扱い、エージェントがステージごとに競う。

```
ステージ1：BTC/USDT（現在）
ステージ2以降：USD/JPY・ゴールド等（将来）
```

ステージをまたいだ成績比較のため**内部評価は常に円換算に統一**。

ステージ制を見越した抽象化を最初から維持すること：
- `ExchangeClient` はシンボル・取引所を差し替え可能（実装済み）
- `collectors/` は価格ソースをステージ設定から動的に選択できる設計に
- 市場クローズ判定はステージの `market_type` に応じて自動スキップ

```
実行環境    : Ubuntu自宅サーバー（~/local/crypto-agent/）
LLM        : Ollama（qwen3.5:9b）Docker運用中・既存コンテナ使用
             ネットワーク: ollama_default（external: true）
言語        : Python
DB         : SQLite（data/crypto_bot.db）
ダッシュ    : FastAPI（Port 8080）
コンテナ    : Docker Compose（docker compose up -d 一発起動）
外部アクセス: Tailscale（将来Cloudflare Tunnelに移行可能な設計）
通知・会話  : Telegram Bot
Obsidian   : vault/ をResilio Syncで同期
取引所      : 抽象層+CCXT（.envのEXCHANGE_ID=coincheck等を変えるだけで切替）
Windows側  : E:\downloads\work\crypto-agent\（Resilio Sync同期済み）
```

---

## ディレクトリ構造

```
crypto-agent/
├── CLAUDE.md               ← このファイル
├── docker-compose.yml
├── .env
├── .env.example
├── bot/
│   ├── Dockerfile
│   ├── main.py             ← Phase 2 対応済み
│   ├── requirements.txt
│   ├── logger.py           ← 構造化ログ（vault/logs/へ出力・Phase 2 NEW）
│   ├── agents/
│   │   ├── __init__.py
│   │   ├── base_agent.py       ← LLM・persona読み込みのみ
│   │   ├── player_agent.py     ← 取引・感情・退場（Phase 2 NEW）
│   │   ├── analyst_agent.py    ← 共通コンテキスト生成（Phase 2 NEW）
│   │   ├── observer_agent.py   ← 司会者（Phase 2 NEW）
│   │   └── agent_manager.py    ← 統括オーケストレーター（Phase 2 NEW）
│   ├── collectors/
│   │   ├── __init__.py
│   │   └── price.py            ← Phase 3でnews.py/sentiment.py/search.py追加予定
│   ├── exchange/
│   │   ├── __init__.py
│   │   ├── base.py
│   │   └── simulator_client.py
│   ├── memory/
│   │   ├── __init__.py
│   │   └── db.py               ← agent_state テーブル追加（Phase 2）
│   └── llm/
│       ├── __init__.py
│       ├── base.py
│       └── ollama_client.py    ← extract_json()に3段階フォールバック実装済み
├── web/
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── app.py                  ← /api/portfolio がポートフォリオ+感情を統合返却
│   └── static/
│       └── index.html          ← Phase 2対応・ポートフォリオパネル追加済み
├── data/
│   └── crypto_bot.db
└── vault/
    ├── specs/
    ├── agents/
    │   ├── agent_a/persona.md   ← テクニカリスト
    │   ├── agent_b/persona.md   ← マクロ番長（Phase 2 NEW）
    │   ├── agent_c/persona.md   ← コントラリアン（Phase 2 NEW）
    │   └── observer/persona.md  ← 司会者（Phase 2 NEW）
    ├── shared/
    ├── logs/               ← 日次JSON Linesログ（Resilio Sync対象・Git除外）
    └── reports/
        ├── daily/
        └── weekly/
```

---

## エージェント構成

| ID | 種別 | 役割 | 取引 |
|---|---|---|---|
| analyst | システム | 情報収集・スコア化・共通コンテキスト配布 | しない |
| agent_a | Player | テクニカリスト・無口・数字重視 | する |
| agent_b | Player | マクロ番長・饒舌・ニュース重視 | する |
| agent_c | Player | コントラリアン・天邪鬼・逆張り | する |
| observer | Narrator | 毒舌解説者・低頻度・実況担当 | しない |
| auditor | 将来候補 | 成績評価・発言権重み調整 | しない |

名前は未決定（persona.mdで管理）。

**役割の境界**
- Analystが情報収集・スコア化を1回だけ実行して全Playerに配布
- Playerは共通コンテキストを受け取り、persona.mdの重みづけで個別解釈
- スコアは参考情報・最終判断はLLMのキャラクターに委ねる（機械変換しない）
- FinBERTは不採用・スコア化もOllamaで統一

**感情システム**：各エージェントが confidence（0〜100）とmood（-100〜+100）を保持。
連敗で弱気・大勝ではしゃぐ・他の失敗をいじる・ミスを引きずる。
感情値はDBに永続化し、Docker再起動後も保持する。

**内部財布ロック**：portfolioテーブルに `locked_usdt` / `locked_btc` あり。
注文時にロック→約定でリリース→失敗時はロック解除。実取引時の競合状態を防止。

**Auditor（将来候補）**：ログはDBに蓄積中。追加時はログを読むだけで動く設計。

**ハードガード**：レバレッジ・追証は物理的に不可能な設計。保有額以上の発注コード不可。
退場ライン：初期資金の10%を下回ったら取引停止・退場処理。損切りラインはNone不可。

---

## 情報収集

| ソース | 種別 | 備考 |
|---|---|---|
| Binance公開API | 価格・テクニカル | RSI・MA7/25・BB計算はPythonで実施 ✅ |
| CryptoPanic RSS | ニュース | 無料・キー不要（Phase 3 🔄） |
| Fear & Greed Index | 市場感情 | alternative.me 無料API（Phase 3 🔄） |
| Tavily API | 自律追加検索 | 必要な時のみ・1サイクル3クエリ上限（Phase 3 🔄） |

---

## 記憶システム

```
短期 : 毎サイクルのプロンプト内（直近5〜10件の取引ログ）
中期 : SQLite保存・週1回LLMが圧縮
長期 : vault/agents/{id}/memory_core.md（Obsidianで閲覧・編集可能）
       ※ 退場時に敗北記録が自動追記される（Phase 2実装済み）
```

---

## LLM抽象層

```python
class LLMClient:
    def generate(self, prompt: str, system: str = "") -> str: ...

# 実装済み: OllamaClient
# 将来: ClaudeClient / OpenAIClient / GeminiClient
```

**JSON抽出**（qwen3のthinkingタグ対策・3段階フォールバック実装済み）:
- 実装: `bot/llm/ollama_client.py` の `extract_json()` を参照
- 貪欲マッチ `\{.*\}` で最外層の `{}` を取得（非貪欲だと最初の`}`で切れる）
- Markdownコードブロック除去 → 改行除去 → 正規表現個別抽出の順でフォールバック

---

## 起動手順（Ubuntuサーバー側）

```bash
cd ~/local/crypto-agent

cat .env

docker compose up -d --build

docker compose logs -f bot

# ダッシュボード
# http://{UbuntuのTailscale IP}:8080
```

---

## 実装フェーズ

| Phase | 状態 | 内容 |
|---|---|---|
| 1 | ✅ 完了 | Docker化・単一エージェント・基本サイクル・簡易ダッシュボード |
| 2 | ✅ 完了 | 3体+司会者・感情システム・persona.md・エージェント間やり取り・構造化ログ・ポートフォリオダッシュボード |
| 3 | 🔄 次 | ニュース(CryptoPanic)・Fear&Greed・Tavily追加検索・友人発言DB投入・URL取得 |
| 4 | 待機 | Telegram Bot・日報週報生成・オーナーアナウンス・Obsidianレポート連携 |
| 5 | 待機 | WebSocketリアルタイム更新・管理画面・ペーパートレード比較パネル |
| 6 | 待機 | 記憶圧縮（週次LLM要約）・情報ソース自律管理・エージェント自己評価 |
| 7 | 待機 | ステージ制・FX対応・市場クローズスキップ・ステージ間比較 |

---

## 未決定事項

| 項目 | 状態 |
|---|---|
| 日報の生成時刻（朝9時 or 深夜0時） | 未決定 |
| 司会者・各エージェントの正式名前 | 未決定 |

---

## 引き継ぎ時の指示例

```
「CLAUDE.mdを読みました。現在Phase 3の実装を進めています。
 bot/collectors/news.py（CryptoPanic RSS + LLMスコア化）と
 bot/collectors/sentiment.py（Fear & Greed）を作成し、
 bot/agents/analyst_agent.py に組み込んでください。
 vault/specs/02_memory_and_data.md のPhase 3実装ガイドも参照。」
```

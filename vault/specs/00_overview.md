# AI自律取引ボット 仕様書
## 00 - プロジェクト概要・システム全体設計

> このファイルはLLMが実装時に参照するための仕様書です。
> 実装の判断に迷った場合はこのファイル群を参照してください。

---

## プロジェクトの目的

ローカルLLMを中核とした自律型仮想通貨取引シミュレーションボットの構築。
複数のAIエージェントが情報収集・思考・判断・取引を自律的に行い、その様子をオーナーが観察・介入できるシステム。

**現段階はシミュレーションのみ。実資金は使用しない。**

---

## 基本方針

- シンプルさ優先（コードの山を小さく・メンテナンスしやすく）
- エージェントのキャラクター性を重視
- 日本語対応を優先
- 将来の実取引移行・マルチアセット対応を見据えた拡張可能な設計
- レバレッジ・追証は物理的に不可能な設計（ハードガード）

---

## システム全体構成

```
オーナー（あなた）
  │
  ├── Telegram（通知・雑談・友人発言投入・アナウンス）
  │
  ├── ダッシュボード（ブラウザ・PC/モバイル対応）
  │     └── Tailscale経由でアクセス
  │
  └── Obsidian（仕様書・エージェント記憶・レポート閲覧・管理）
        └── Resilio Syncで同期（Ubuntu→Windows・モバイル）

Ubuntuサーバー ~/crypto-agent/
  │
  ├── Docker Compose（docker compose up -d 一発起動）
  │     ├── bot コンテナ（取引サイクル・エージェント・スケジューラー）
  │     ├── web コンテナ（FastAPI + WebSocket ダッシュボード）
  │     └── ollama コンテナ（既存・external network経由で接続）
  │
  ├── data/ （Docker外・永続化）
  │     └── crypto_bot.db（SQLite）
  │
  └── vault/ （Docker外・Obsidian Vault）
        └── Resilio Syncで同期
```

---

## 取引対象

| フェーズ | 対象 | 備考 |
|---|---|---|
| 初期〜Phase 6 | BTC/USDT のみ | Binance公開API・APIキー不要 |
| Phase 7以降 | ステージ制で順次追加 | 下記「ステージ制設計」参照 |

---

## ステージ制設計（将来構想）

### 概念

取引対象をゲームの「ステージ」として扱い、エージェントがステージごとに競う設計。

```
ステージ1：BTC/USDT（現在・仮想通貨）
  └── 高ボラティリティ・24時間365日稼働

ステージ2：USD/JPY（将来・為替）
  └── 低ボラティリティ・平日のみ稼働
  └── レバレッジ1倍設定で実質現物に近い運用

ステージ3以降：EUR/JPY・XAU/USD（ゴールド）など
```

### ステージの切り替えルール（案）

```
オーナーが管理画面またはTelegramで宣言
  └── 「次のステージはUSD/JPYだ」
        ↓
司会者がアナウンス・エージェントが反応
        ↓
新ステージのシンボル・情報ソースに切り替え
```

### ステージごとに変わるもの

| 項目 | BTCステージ | FXステージ |
|---|---|---|
| 取引シンボル | BTC/USDT | USD/JPY |
| 価格ソース | Binance公開API | OANDA APIなど |
| 情報ソース | CryptoPanic・Fear&Greed | FRB・日銀ニュース |
| 稼働時間 | 24時間365日 | 平日のみ（土日スキップ） |
| ハードガード | 現物のみ | レバレッジ1倍固定 |
| 評価通貨 | 円換算で統一 | 円換算で統一 |

### ステージ対応のDB設計（Phase 7で追加）

```sql
CREATE TABLE stages (
    stage_id    TEXT PRIMARY KEY,
    symbol      TEXT,
    market_type TEXT,               -- 'crypto', 'fx', 'commodity'
    price_source TEXT,
    is_active   INTEGER DEFAULT 0,
    started_at  TEXT,
    ended_at    TEXT,
    clear_condition TEXT
);

CREATE TABLE stage_results (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    stage_id    TEXT,
    agent_id    TEXT,
    final_total REAL,
    pnl_pct     REAL,
    ended_at    TEXT
);
```

---

## 動作サイクル概要

```
スケジューラー（1時間ごと）
  │
  ├── 1. Analystが情報収集・スコア化（1回だけ実行・全員に配布）
  │     ├── BTC価格・テクニカル指標（Binance公開API）
  │     ├── ニュース取得（CryptoPanic RSS）
  │     ├── ニュースをLLMでスコア化・カテゴリ分類（-1.0〜+1.0）
  │     ├── 市場感情（Fear & Greed Index）
  │     ├── 未読の友人発言（DBから取得）
  │     └── 共通コンテキストとして整形・全Playerに配布
  │
  ├── 2. 追加検索フェーズ（必要な場合のみ）
  │     └── Analystが判断 → Tavily API（最大3クエリ）
  │
  ├── 3. 各Playerが独立して判断（共通コンテキストを受け取って解釈）
  │     └── BUY / SELL / HOLD + 理由 + 感情コメント
  │     ※ 判断の解釈はPersonaの重みづけ設定で個別化
  │
  ├── 4. Player間のやり取り生成（判断が割れた場合）
  │
  ├── 5. Narratorのコメント生成（条件トリガー）
  │
  ├── 6. シミュレーター実行
  │     └── 仮想ポートフォリオに反映・損益計算
  │
  ├── 7. ログ保存（SQLite）
  │
  ├── 8. タイムライン更新（ダッシュボード）
  │
  └── 9. Telegram通知（条件該当時）
```

---

## 技術スタック

| 役割 | 採用技術 |
|---|---|
| メインボット | Python |
| LLM | Ollama（qwen3.5:9b 推奨）・既存Dockerコンテナ使用 |
| LLM抽象層 | 独自クライアント層（Ollama/Claude/GPT/Gemini切替可） |
| 取引所抽象層 | 独自クライアント層 + CCXT（.envの1行で切り替え） |
| ダッシュボード | FastAPI + WebSocket + HTML/CSS/JS |
| DB | SQLite |
| コンテナ管理 | Docker Compose（ollama_defaultネットワークにjoin） |
| 外部アクセス | Tailscale |
| Obsidian同期 | Resilio Sync |
| 通知・会話 | Telegram Bot API |
| 追加検索 | Tavily API（無料枠） |

---

## 開発フェーズ

| フェーズ | テーマ | 主な内容 |
|---|---|---|
| **Phase 1** | 土台構築 | ✅ Docker化・単一エージェント・基本サイクル・簡易ダッシュボード |
| **Phase 2** | マルチエージェント | ✅ 3体+司会者・感情システム・persona.md・エージェント間やり取り・構造化ログ |
| **Phase 3** | 情報強化 | 🔄 ニュース(CryptoPanic)・Fear&Greed・Tavily追加検索・友人発言DB投入・URL取得 |
| **Phase 4** | コミュニケーション | Telegram Bot・日報週報生成・オーナーアナウンス・Obsidianレポート連携 |
| **Phase 5** | UX強化 | WebSocketリアルタイム更新・管理画面・ペーパートレード比較パネル |
| **Phase 6** | 自律化 | 記憶圧縮（週次LLM要約）・情報ソース自律管理・エージェント自己評価 |
| **Phase 7** | ステージ制対応 | ステージ概念の導入・FX対応・市場クローズスキップ・ステージ間成績比較 |

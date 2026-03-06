# AI自律取引ボット 仕様書
## 03 - ダッシュボード・データベース設計

---

## ダッシュボード設計

- バックエンド：FastAPI（Python）
- リアルタイム更新：WebSocket（Phase 5で実装）
- フロントエンド：HTML / CSS / JavaScript（単一ファイル）
- アクセス：Tailscale経由

### レイアウト構成（Phase 5完成形）

```
┌──────────────────────────────────────────────┐
│ ヘッダー：システム名 / 最終更新 / 稼働状態    │
├──────────────────────────────────────────────┤
│ メインチャート（BTC価格・BB・ポジションライン）│
├───────────────┬──────────────────────────────┤
│ エージェント  │ タイムライン                  │
│ 状況・ランキング│ 判断・発言・ニュース反応      │
├───────────────┴──────────────────────────────┤
│ 友人情報を投入               [送信]           │
└──────────────────────────────────────────────┘
```

### タイムラインの投稿タイプ

| タイプ | アイコン | 内容 |
|---|---|---|
| エージェント判断 | 🤖A/B/C | action・確信度・キャラクター発言 |
| エージェント感情 | 💭 | 感情が滲み出た一言 |
| エージェント間やり取り | 💬 | 判断が割れた時のやり取り |
| ニュース反応 | 📰 | ニュース概要＋各エージェントの反応 |
| 司会者コメント | 🎙️ | システムイベントや全体総括 |
| オーナーアナウンス | 📢 | オーナーの声明＋エージェントの反応 |
| 友人発言 | 👥 | 「友人情報を受け取った」通知 |
| システムイベント | ⚙️ | 起動・エラー・退場など |

### ランキング表示（ペーパートレード比較含む）

| エントリー | 説明 |
|---|---|
| Agent-A/B/C | 実際のエージェント |
| 合議体 | 全員の多数決判断（将来） |
| HOLDのみ | 初期資金をHOLDし続けた場合 |
| 逆張り | 全エージェントの逆に動いた場合 |
| BTC単純保有 | 初期にBTCを買ってHOLDした場合 |

---

## データベース設計（SQLite）

### `portfolio`

```sql
CREATE TABLE portfolio (
    agent_id        TEXT PRIMARY KEY,
    usdt            REAL,
    locked_usdt     REAL DEFAULT 0,
    btc             REAL,
    locked_btc      REAL DEFAULT 0,
    initial_usdt    REAL,
    peak_total      REAL,
    status          TEXT DEFAULT 'active',   -- 'active', 'retired'
    mode            TEXT DEFAULT 'simulation',
    joined_at       TEXT,
    updated_at      TEXT
);
```

### `trades`

```sql
CREATE TABLE trades (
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
```

### `timeline`

```sql
CREATE TABLE timeline (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp   TEXT,
    type        TEXT,
    agent_id    TEXT,
    content     TEXT,
    is_read     INTEGER DEFAULT 0
);
```

### `agent_state`

```sql
CREATE TABLE agent_state (
    agent_id        TEXT PRIMARY KEY,
    confidence      INTEGER DEFAULT 50,
    mood            INTEGER DEFAULT 0,
    streak_win      INTEGER DEFAULT 0,
    streak_loss     INTEGER DEFAULT 0,
    last_mistake    TEXT,
    updated_at      TEXT
);
```

### `agent_retirements`

```sql
CREATE TABLE agent_retirements (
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
```

### `exchange_events`

```sql
CREATE TABLE exchange_events (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp   TEXT,
    event_type  TEXT,
    from_value  TEXT,
    to_value    TEXT,
    reason      TEXT,
    snapshot    TEXT
);
```

### `friend_inputs`

```sql
CREATE TABLE friend_inputs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp   TEXT,
    content     TEXT,
    source      TEXT,
    is_read     INTEGER DEFAULT 0
);
```

### `owner_announcements`

```sql
CREATE TABLE owner_announcements (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp       TEXT,
    content         TEXT,
    observer_reply  TEXT,
    agent_replies   TEXT,
    is_processed    INTEGER DEFAULT 0
);
```

### `sources`

```sql
CREATE TABLE sources (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    name            TEXT,
    url             TEXT,
    type            TEXT,
    scope           TEXT,
    is_active       INTEGER DEFAULT 1,
    usefulness_score REAL DEFAULT 1.0,
    added_by        TEXT,
    updated_at      TEXT
);
```

---

## 管理画面設計

ダッシュボード（FastAPI）と同一アプリ内の `/admin` ルート。
ヘッダーの [観戦] [管理] タブで切り替える。

### 各セクションの機能

**エージェント管理**：一覧・新規追加・一時停止・資金貸与・persona.md編集・実取引スイッチ

**取引所設定**：現在の取引所表示・変更・APIキー管理・接続テスト

**情報ソース管理**：共有ソース有効/無効・追加・申請承認

**システム設定**：サイクル間隔・初期資金・損切りライン・退場ライン・日報時刻

**システム操作**：ボット停止・再開・手動サイクル実行・DBバックアップ・ログ

### simulation→live切り替え時の確認ダイアログ

```
⚠️ {エージェント名} を実取引モードに切り替えます。
実際の資金が動きます。本当によろしいですか？

[キャンセル]  [切り替える]
```

---

## 日報フォーマット（vault/reports/daily/YYYY-MM-DD.md）

```markdown
# 日報 YYYY年MM月DD日

## 🎙️ 総括（観測者）
（司会者による一日の総括コメント）

## 📊 損益サマリー
| エージェント | 本日損益 | 累計損益 | 判断回数 |

## 📈 各エージェントの判断と理由

## 📰 印象的なニュース・イベント

## 💭 各エージェントの反省コメント

## 🔮 明日の予測・方針

## 📢 オーナーアナウンス
```

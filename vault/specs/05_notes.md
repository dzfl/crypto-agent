# AI自律取引ボット 仕様書
## 05 - 未決定事項・変更履歴・実装ガイド

---

## 未決定事項（実装前に決めること）

| 項目 | 状態 | メモ |
|---|---|---|
| 日報の生成時刻 | ⏳ 未決定 | 朝9時 or 深夜0時 |
| 司会者の名前 | ⏳ 未決定 | 仮称「Observer」 |
| Agent-Aの名前 | ⏳ 未決定 | 仮称「テクニカリスト」 |
| Agent-Bの名前 | ⏳ 未決定 | 仮称「マクロ番長」 |
| Agent-Cの名前 | ⏳ 未決定 | 仮称「コントラリアン」 |

---

## 実装時の注意事項

### LLMへの指示
- JSON出力を求める場合は temperature: 0.3 以下に設定（将来）
- JSON解析は正規表現で `{...}` を抽出する方式を使う
- qwen3系は `<think>` タグが出力に混入するため除去処理を入れる

```python
import re, json

def extract_json(raw: str) -> dict:
    # <think>タグ除去
    raw = re.sub(r'<think>.*?</think>', '', raw, flags=re.DOTALL)
    # Markdownコードブロック除去
    raw = re.sub(r'```(?:json)?\s*', '', raw).strip()
    # 貪欲マッチで最外層の{〜}を取得（非貪欲だと最初の}で切れるため不可）
    match = re.search(r'\{.*\}', raw, re.DOTALL)
    if not match:
        raise ValueError(f"JSON not found in: {raw[:200]}")
    # 3段階フォールバックでパース（実装はollama_client.pyを参照）
    return json.loads(match.group())
```

### persona.mdの読み込み
- 毎サイクルの起動時に読み込む（キャッシュしない）
- オーナーがファイルを編集した場合、次サイクルから反映される

### 感情パラメータの永続化
- サイクルをまたいで保持するため、必ずDBに保存する
- メモリ上だけで管理するとDocker再起動時にリセットされる

### ハードガードの実装

```python
def execute_trade(action, amount_usdt, portfolio):
    # 保有額以上は絶対に使えない
    if amount_usdt > portfolio.usdt:
        amount_usdt = portfolio.usdt
    # 損切りラインが None の場合は拒否
    if portfolio.stop_loss_pct is None:
        raise ValueError("損切りラインが設定されていません")
```

---

## Phase 2 実装チェックリスト

| 項目 | 状態 |
|---|---|
| Docker化・単一エージェント・基本サイクル | ✅ |
| 3体 PlayerAgent（A/B/C） | ✅ |
| ObserverAgent（司会者） | ✅ |
| AnalystAgent（共通コンテキスト生成） | ✅ |
| AgentManager（オーケストレーション） | ✅ |
| 感情システム（confidence/mood/streak） | ✅ |
| 感情永続化（agent_stateテーブル） | ✅ |
| 大勝/大敗時の感情追加更新（±10%） | ✅ |
| persona.md 毎サイクル読み込み | ✅ |
| 判断割れ時のエージェント間会話生成 | ✅ |
| Observer条件トリガーコメント | ✅ |
| 退場処理（最後の一言・月DB記録） | ✅ |
| memory_core.md退場記録書き込み | ✅ |
| 内部財布ロックハードガード | ✅ |
| 棄切りライン（サイクル開始時チェック） | ✅ |
| 構造化ログ（vault/logs/YYYY-MM-DD.jsonl） | ✅ |
| ダッシュボードポートフォリオパネル | ✅ |
| Git LANリポジトリ・公開GitHub | ✅ |

---

## Phase 2 実装ノート

### ファイル構成（Phase 2 追加分）

```
bot/agents/
  base_agent.py       ← LLMクライアントとpersona読み込みのみ（シンプル化）
  player_agent.py     ← 取引・感情・退場処理（NEW）
  analyst_agent.py    ← 共通コンテキスト生成（NEW）
  observer_agent.py   ← 司会者コメント（NEW）
  agent_manager.py    ← 全エージェント統括（NEW）

vault/agents/
  agent_a/persona.md  ← 更新
  agent_b/persona.md  ← NEW
  agent_c/persona.md  ← NEW
  observer/persona.md ← NEW
```

### サイクルの流れ（Phase 2）

```
AgentManager.run_cycle()
  1. analyst.build_context()      → 市場データを整形・スコア化
  2. player_a.run_cycle()         → 独立して判断・取引実行・感情更新
  3. player_b.run_cycle()         → 同上
  4. player_c.run_cycle()         → 同上
  5. _generate_interaction()      → 判断が割れた場合に会話を生成
  6. observer.comment_on_decisions() → 条件トリガーでコメント
  7. 退場・連勝連敗チェック       → Observerが追加コメント
```

### agent_stateテーブル（Phase 2追加）

```sql
CREATE TABLE agent_state (
    agent_id    TEXT PRIMARY KEY,
    confidence  INTEGER DEFAULT 50,
    mood        INTEGER DEFAULT 0,
    streak_win  INTEGER DEFAULT 0,
    streak_loss INTEGER DEFAULT 0,
    last_mistake TEXT,
    updated_at  TEXT
);
```

### portfolioテーブル（entry_price列追加）

既存の portfolio テーブルに entry_price 列が追加された。
Docker 再起動後もエントリー価格が保持されるため、損切り判定が正確になった。

---

## 注文方式に関する考察（実取引移行時に必読）

**現在：成行注文のみ**

| 注文種別 | 現状 | 課題 |
|---|---|---|
| 成行（現在） | ✅ 実装済み | 1時間サイクルなので段差なしで許容範囲 |
| 運用ストップ（損切り） | △ サイクル開始時チェックのみ | **主要課題**：1時間以内の急恐に気づけない |
| 指値 | ❌ 未実装 | 実取引時のスリッページ対策として有効 |
| OCO注文 | ❌ 未実装 | 実取引時に指値+逆指値を同時発注で管理 |

**実取引移行時の課題**：現在の損切りロジックは「サイクル開始時に価格をチェック」するのみ。
1時間以内に-10%などの急変動があっても次のサイクルまで気づかない。
実取引移行時は取引所側にOCO注文（指値+逆指値の組合せ）を発注する設計に変更すること。

## 積み残し事項

- 同タイミングでエージェント間の注文が衝突した場合の処理（実取引移行時に設計）
- 退場ラインの数値調整（現在：初期資金の10%）は運用しながら調整可

---

## 変更履歴

| 日付 | バージョン | 内容 |
|---|---|---|
| 2026-03-05 | v1.0 | 初版作成 |
| 2026-03-05 | v1.1 | Analyst役割追加・財布ロック設計追加 |
| 2026-03-05 | v1.2 | ステージ制将来設計追加・フェーズ改訂 |
| 2026-03-06 | v2.0 | Phase 2 実装：マルチエージェント・感情システム・persona.md・エージェント間やり取り |
| 2026-03-07 | v2.1 | ログ機構追加・JSONパース強化・大勝/大敗感情更新実装・memory_core.md退場記録実装 |

---

## 仕様書ファイル一覧

| ファイル | 内容 |
|---|---|
| `00_overview.md` | プロジェクト概要・システム全体設計・フェーズ |
| `01_agents.md` | エージェント個性・感情システム・persona.mdフォーマット |
| `02_memory_and_data.md` | 記憶の3層構造・情報収集・プロンプトテンプレート |
| `03_dashboard_and_db.md` | ダッシュボードレイアウト・DBスキーマ・管理画面 |
| `04_observer_telegram_infra.md` | 司会者・Telegramコマンド・Docker・インフラ |
| `05_notes.md` | 未決定事項・実装注意事項・変更履歴（このファイル） |

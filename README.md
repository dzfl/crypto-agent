# AI仮想通貨取引ボット - セットアップ手順

## 必要なもの
- Python 3.10以上
- Ollama（インストール済み・qwen3系モデルあり）
- インターネット接続

---

## セットアップ手順

### 1. ライブラリのインストール（1回だけ）

```bash
pip install requests pandas schedule
```

### 2. ファイルをフォルダに置く

好きな場所に `crypto_bot.py` を置いてください。
例: `C:\Users\あなたの名前\crypto_bot\crypto_bot.py`

### 3. Ollamaが起動していることを確認

```bash
ollama list
```
qwen3.5:9b または qwen3:8b が表示されればOKです。

---

## 実行方法

### まず1回だけテスト実行（おすすめ）

```bash
python crypto_bot.py --once
```

正常に動けば以下のような出力が出ます：
```
[価格] BTC/USDT: $98,500.00 (+2.30%) RSI:58.3
[ニュース] 8件取得
[感情] Fear & Greed: 65 (Greed)
[LLM] 判断: HOLD (確信度:0.6) - RSIが中立圏...
[ダッシュボード] 生成完了 → dashboard.html
```

### 自動ループ起動（1時間ごとに繰り返す）

```bash
python crypto_bot.py
```

停止するには `Ctrl+C` を押してください。

### ダッシュボードだけ更新

```bash
python crypto_bot.py --dash
```

---

## ダッシュボードの確認

同じフォルダに `dashboard.html` が生成されます。
ブラウザでこのファイルを開いてください。

---

## カスタマイズ

`crypto_bot.py` の冒頭 `CONFIG` の値を変更することで動作を調整できます：

| 設定項目 | デフォルト | 説明 |
|---|---|---|
| `ollama_model` | `qwen3.5:9b` | 使用するモデル（qwen3:8bも可） |
| `interval_seconds` | `3600` | 実行間隔（秒）。1800=30分 |
| `initial_usdt` | `100000.0` | 仮想初期資金 |
| `trade_ratio` | `0.2` | 1回の取引で使う資金の割合（20%） |
| `stop_loss_pct` | `-0.05` | 損切りライン（-5%） |

---

## トラブルシューティング

### LLMが応答しない
→ Ollamaが起動しているか確認: `ollama list`

### JSON解析エラーが出る
→ モデルをqwen3.5:9bに変更するか、CONFIG内の`temperature`を0.1に下げてみる

### 価格取得エラー
→ インターネット接続を確認。Binanceが地域制限されている場合はVPN経由で試す

---

## ファイル構成

```
crypto_bot.py     ← メインスクリプト
crypto_bot.db     ← 取引ログ（自動生成）
dashboard.html    ← ダッシュボード（自動生成）
README.md         ← この手順書
```

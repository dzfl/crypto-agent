"""
AI自律取引ボット - Phase 2 メインループ
・Analyst + 3体の Player + Observer が協調して動作
・AgentManager がサイクルを統括
・Docker Compose で起動: docker compose up -d
"""

import os
import time
import schedule
from datetime import datetime, timezone, timedelta
from dotenv import load_dotenv

load_dotenv()

JST = timezone(timedelta(hours=9))


def now_jst() -> str:
    return datetime.now(JST).strftime("%Y-%m-%d %H:%M:%S")


# ─── 初期化 ──────────────────────────────────────────────────

from memory import init_db
from collectors import get_market_data, format_market_data_for_prompt
from agents import AgentManager
import logger


def create_manager() -> AgentManager:
    initial_usdt = float(os.getenv("INITIAL_USDT", "100000"))
    return AgentManager(initial_usdt=initial_usdt)


# ─── サイクル ────────────────────────────────────────────────

def run_cycle(manager: AgentManager):
    print(f"\n{'='*56}")
    print(f"  [{now_jst()}]  サイクル開始")
    print(f"{'='*56}")

    try:
        print("📊  市場データを取得中...")
        market_data = get_market_data("BTCUSDT")
        market_text = format_market_data_for_prompt(market_data)
        logger.log_cycle_start(market_data)
        print(f"   BTC: ${market_data['price']:>10,.0f}  "
              f"RSI:{market_data['rsi_14']}  {market_data['bb_position']}")

        print("🤖  エージェント判断中...")
        result = manager.run_cycle(market_data, market_text)

        # サマリー表示
        print("\n📋  判断サマリー:")
        for d in result["decisions"]:
            bal = d["balance"]["total_usdt"]
            print(f"   {d['agent_id']:8s}  {d['action']:8s}  "
                  f"合計 ${bal:>10,.0f}  {d.get('comment','')[:30]}")

        logger.log_cycle_end(result["decisions"])

        if result["observer_comment"]:
            print(f"\n🎙️  Observer: {result['observer_comment']}")

        if result["interaction"]:
            print("\n💬  エージェント間:")
            for m in result["interaction"]:
                print(f"   [{m.get('agent_id','?')}] {m.get('message','')}")

        # 全員退場チェック
        status = manager.get_status()
        if not status["active_players"]:
            print("\n💀  全エージェントが退場しました。ボットを停止します。")
            raise SystemExit("全員退場")

    except SystemExit:
        raise
    except Exception as e:
        logger.log_error("main", "run_cycle", str(e))
        print(f"❌  サイクルエラー: {e}")
        import traceback
        traceback.print_exc()

    print(f"  [{now_jst()}]  サイクル完了\n")


# ─── エントリーポイント ──────────────────────────────────────

def main():
    print("🚀  AI自律取引ボット  Phase 2  起動")
    print(f"   Ollama : {os.getenv('OLLAMA_HOST')}")
    print(f"   Model  : {os.getenv('OLLAMA_MODEL')}")
    print(f"   Mode   : {os.getenv('EXCHANGE_MODE', 'simulation')}")

    init_db()
    logger.rotate()
    print("✅  DB 初期化完了")
    logger.log_system("startup", f"model={os.getenv('OLLAMA_MODEL')} interval={os.getenv('CYCLE_INTERVAL_MINUTES')}min")

    manager = create_manager()
    print("✅  AgentManager 初期化完了  "
          f"（Players: {list(manager.players.keys())}）")

    # 起動アナウンス（Observer）
    manager.startup()

    # 初回サイクル即実行
    run_cycle(manager)

    interval = int(os.getenv("CYCLE_INTERVAL_MINUTES", "60"))
    schedule.every(interval).minutes.do(run_cycle, manager=manager)
    print(f"⏰  {interval} 分ごとに自動実行")

    while True:
        schedule.run_pending()
        time.sleep(30)


if __name__ == "__main__":
    main()

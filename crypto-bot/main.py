"""暗号資産 仮想売買ボット

使い方:
  python main.py backtest --days 90     過去90日の実データで検証
  python main.py backtest --demo        ダミーデータで動作確認（ネット不要）
  python main.py paper                  実際の価格で仮想売買を続ける（Ctrl+Cで終了）
  python main.py status                 仮想売買の成績を表示
  python main.py reset                  仮想売買の記録を消して最初から
"""
import argparse
import json
import os
import sys

from bot import backtest, data, live

HERE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(HERE, "state.json")
LOG = os.path.join(HERE, "trades.log")


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="暗号資産 仮想売買ボット（実際の注文は出しません）")
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("backtest", help="過去データで検証")
    b.add_argument("--days", type=int, default=90)
    b.add_argument("--demo", action="store_true", help="ダミーデータを使う")
    b.add_argument("--seed", type=int, default=1)
    b.add_argument("--detail", action="store_true", help="買いのたびに3つの判断理由を表示")
    sub.add_parser("paper", help="実際の価格で仮想売買")
    sub.add_parser("status", help="仮想売買の成績")
    sub.add_parser("reset", help="仮想売買の記録を削除")
    args = ap.parse_args()

    with open(os.path.join(HERE, "config.json"), encoding="utf-8") as f:
        cfg = json.load(f)

    if args.cmd == "backtest":
        if args.demo:
            print("※ ダミーデータ（実際の相場ではありません）で動作確認しています\n")
            candles = data.demo_history(args.days, args.seed)
        else:
            print(f"bitbank から過去 {args.days} 日分の1時間足を取得中...")
            candles = data.fetch_history(cfg["pair"], args.days, os.path.join(HERE, "cache"))
        _, log, text = backtest.run(candles, cfg, verbose=args.detail)
        print("\n".join(log[-60:]))
        if len(log) > 60:
            print(f"...（古い {len(log) - 60} 行は省略）")
        print("\n" + text)
    elif args.cmd == "paper":
        live.run(cfg, STATE, LOG)
    elif args.cmd == "status":
        print(live.status(cfg, STATE))
    elif args.cmd == "reset":
        for p in (STATE, LOG):
            if os.path.exists(p):
                os.remove(p)
        print("仮想売買の記録を削除しました。")


if __name__ == "__main__":
    main()

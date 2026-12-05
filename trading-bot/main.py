"""仮想売買ボット（暗号資産 / 米国株）。実際の注文は出さない。

使い方（--market を省略すると暗号資産）:
  python main.py backtest --days 90                 暗号資産: 過去90日の実データで検証
  python main.py backtest --market stock --days 90  米国株:   過去90日の実データで検証（Alpacaのキーが必要）
  python main.py backtest --market stock --demo     ダミーデータで動作確認（ネット不要）
  python main.py paper --market stock               実際の価格で仮想売買を続ける（Ctrl+Cで終了）
  python main.py status --market stock              仮想売買の成績を表示
  python main.py reset --market stock               仮想売買の記録を消して最初から
"""
import argparse
import json
import os
import sys

from bot import backtest, data, live

HERE = os.path.dirname(os.path.abspath(__file__))


def load_config(market):
    with open(os.path.join(HERE, f"config_{market}.json"), encoding="utf-8") as f:
        cfg = json.load(f)
    # 運用資金は円で指定し、米国株はドルに換算して運用する
    base = cfg["capital_jpy"] / cfg["usd_jpy"] if cfg["currency"] == "USD" else cfg["capital_jpy"]
    return cfg, base


def make_provider(cfg):
    if cfg["market"] == "crypto":
        return data.Bitbank(cfg)
    from bot.alpaca import Alpaca
    return Alpaca(cfg, HERE)


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--market", choices=["crypto", "stock"], default="crypto",
                        help="crypto=暗号資産（初期値） / stock=米国株")
    ap = argparse.ArgumentParser(description="仮想売買ボット（実際の注文は出しません）")
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("backtest", parents=[common], help="過去データで検証")
    b.add_argument("--days", type=int, default=90)
    b.add_argument("--demo", action="store_true", help="ダミーデータを使う")
    b.add_argument("--seed", type=int, default=1)
    b.add_argument("--detail", action="store_true", help="買いのたびに3つの判断理由を表示")
    for name, h in (("paper", "実際の価格で仮想売買"), ("status", "仮想売買の成績"), ("reset", "仮想売買の記録を削除")):
        sub.add_parser(name, parents=[common], help=h)
    args = ap.parse_args()

    cfg, base = load_config(args.market)
    state = os.path.join(HERE, f"state_{args.market}.json")
    logf = os.path.join(HERE, f"trades_{args.market}.log")
    if args.market == "crypto":  # 以前の版の記録ファイル名を引き継ぐ
        for old, new in (("state.json", state), ("trades.log", logf)):
            old = os.path.join(HERE, old)
            if os.path.exists(old) and not os.path.exists(new):
                os.rename(old, new)

    try:
        if args.cmd == "backtest":
            if args.demo:
                print(f"※ {cfg['name']}: ダミーデータ（実際の相場ではありません）で動作確認しています\n")
                candles = data.demo_history(args.days, cfg, args.seed)
            else:
                print(f"{cfg['name']}（{cfg['symbol']}）の過去 {args.days} 日分の1時間足を取得中...")
                candles = make_provider(cfg).fetch_history(args.days, os.path.join(HERE, "cache"))
            _, log, text = backtest.run(candles, cfg, base, verbose=args.detail)
            print("\n".join(log[-60:]))
            if len(log) > 60:
                print(f"...（古い {len(log) - 60} 行は省略）")
            print("\n" + text)
        elif args.cmd == "paper":
            live.run(cfg, make_provider(cfg), base, state, logf)
        elif args.cmd == "status":
            print(live.status(cfg, make_provider(cfg), state))
        elif args.cmd == "reset":
            for p in (state, logf):
                if os.path.exists(p):
                    os.remove(p)
            print(f"{cfg['name']}の仮想売買の記録を削除しました。")
    except RuntimeError as e:
        print(f"エラー: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()

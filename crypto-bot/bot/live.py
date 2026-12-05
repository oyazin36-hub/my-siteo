"""実際の相場価格を使った仮想売買（ペーパートレード）。注文は出さない。"""
import datetime as dt
import math
import os
import time
import urllib.error

from . import data
from .account import Account, jst, summary
from .strategy import Indicators, evaluate_entry, trend_broken


def _now_ms():
    return int(time.time() * 1000)


def _log(path, text):
    stamp = dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).strftime("%Y/%m/%d %H:%M:%S")
    msg = f"[{stamp}] {text}"
    print(msg, flush=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(msg + "\n")


def load_or_create(state_path, cfg):
    if os.path.exists(state_path):
        return Account.load(state_path)
    return Account(cash_a=cfg["base_capital"], base_capital=cfg["base_capital"])


def step(acc, cfg, logf):
    """1回分の処理。価格を見て、損切り・利確・新しい足での判断を行う。"""
    price = data.fetch_last_price(cfg["pair"])
    now = _now_ms()

    def closed(t):
        _log(logf, f"売り（{t['reason']}）@ {t['exit']:,.0f}  損益 {t['pnl']:+,.0f}円  口座A {acc.cash_a:,.0f}円")
        moved = acc.sweep(now, cfg)
        if moved:
            _log(logf, f"口座Bへ {moved:,.0f}円を移動（出金手数料 {cfg['withdraw_fee']}円）  口座B {acc.balance_b:,.0f}円")
        if acc.check_floor(cfg):
            _log(logf, acc.stop_reason)

    p = acc.position
    if p and price <= p["stop"]:
        closed(acc.sell(price, now, "損切り", cfg))
    elif p and price >= p["take"]:
        closed(acc.sell(price, now, "利確", cfg))

    # 1時間足が新しく確定したら判断する
    candles = [c for c in data.fetch_history(cfg["pair"], 6) if c.ts + data.HOUR_MS <= now]
    if candles and candles[-1].ts > acc.last_candle_ts:
        acc.last_candle_ts = candles[-1].ts
        ind = Indicators(candles, cfg)
        i = len(candles) - 1
        if acc.position and trend_broken(ind, i):
            closed(acc.sell(price, now, "トレンド崩れ", cfg))
        elif not acc.position and not acc.stopped:
            d = evaluate_entry(ind, i, acc.cash_a, cfg)
            _log(logf, f"{jst(candles[-1].ts):%H:%M}の足で判断\n{d.text()}")
            if d.buy:
                unit = price * (1 + cfg["slippage"]) * (1 + cfg["fee_rate"])
                qty = min(d.qty, math.floor(acc.cash_a / unit / cfg["qty_step"]) * cfg["qty_step"])
                if qty >= cfg["min_qty"]:
                    fill = acc.buy(price, qty, d.stop, d.take, now, cfg)
                    _log(logf, f"買い {qty:.4f}BTC @ {fill:,.0f}  損切り {d.stop:,.0f} / 利確 {d.take:,.0f}")
    return price


def run(cfg, state_path, logf):
    acc = load_or_create(state_path, cfg)
    _log(logf, f"仮想売買を開始（{cfg['pair']}）。止めるときは Ctrl+C")
    if acc.stopped:
        _log(logf, f"停止中です: {acc.stop_reason}。やり直すには reset を実行してください")
        return
    try:
        while not acc.stopped:
            try:
                price = step(acc, cfg, logf)
                acc.save(state_path)
                pos = f"保有 {acc.position['qty']:.4f}BTC" if acc.position else "ノーポジション"
                print(f"  現在値 {price:,.0f} / {pos} / 口座A {acc.equity(price):,.0f}円 / 口座B {acc.balance_b:,.0f}円",
                      flush=True)
            except (urllib.error.URLError, RuntimeError, TimeoutError, ValueError) as e:
                _log(logf, f"通信エラー（次回再試行）: {e}")
            time.sleep(cfg["poll_seconds"])
    except KeyboardInterrupt:
        pass
    acc.save(state_path)
    _log(logf, "仮想売買を終了しました")


def status(cfg, state_path):
    if not os.path.exists(state_path):
        return "まだ仮想売買の記録がありません。"
    acc = Account.load(state_path)
    try:
        price = data.fetch_last_price(cfg["pair"])
    except Exception:
        price = acc.position["entry"] if acc.position else 0.0
    return summary(acc, price, cfg, "仮想売買の成績")

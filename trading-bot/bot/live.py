"""実際の相場価格を使った仮想売買（ペーパートレード）。注文は出さない。"""
import datetime as dt
import math
import os
import time
import urllib.error

from . import fmt
from .account import Account, jst, summary
from .data import HOUR_MS
from .strategy import Indicators, evaluate_entry, trend_broken


def _now_ms():
    return int(time.time() * 1000)


def _log(path, text):
    stamp = dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).strftime("%Y/%m/%d %H:%M:%S")
    msg = f"[{stamp}] {text}"
    print(msg, flush=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(msg + "\n")


def load_or_create(state_path, base_capital):
    if os.path.exists(state_path):
        return Account.load(state_path)
    return Account(cash_a=base_capital, base_capital=base_capital)


def step(acc, cfg, provider, logf):
    """1回分の処理。市場が開いていれば、損切り・利確・新しい足での判断を行う。"""
    if not provider.is_open():
        return None
    price = provider.last_price()
    now = _now_ms()
    m = lambda x, sign=False: fmt.money(x, cfg, sign)  # noqa: E731

    def closed(t):
        _log(logf, f"売り（{t['reason']}）@ {fmt.price(t['exit'], cfg)}  損益 {m(t['pnl'], True)}  口座A {m(acc.cash_a)}")
        moved = acc.sweep(now, cfg)
        if moved:
            _log(logf, f"口座Bへ {m(moved)}を移動  口座B {m(acc.balance_b)}")
        if acc.check_floor(cfg):
            _log(logf, acc.stop_reason)

    p = acc.position
    if p and price <= p["stop"]:
        closed(acc.sell(price, now, "損切り", cfg))
    elif p and price >= p["take"]:
        closed(acc.sell(price, now, "利確", cfg))

    # 1時間足が新しく確定したら判断する
    candles = [c for c in provider.fetch_history(cfg["live_history_days"]) if c.ts + HOUR_MS <= now]
    if candles and candles[-1].ts > acc.last_candle_ts:
        acc.last_candle_ts = candles[-1].ts
        ind = Indicators(candles, cfg)
        i = len(candles) - 1
        if acc.position and trend_broken(ind, i):
            closed(acc.sell(price, now, "トレンド崩れ", cfg))
        elif not acc.position and not acc.stopped:
            d = evaluate_entry(ind, i, acc.cash_a, cfg)
            _log(logf, f"{jst(candles[-1].ts):%m/%d %H:%M}の足で判断\n{d.text()}")
            if d.buy:
                unit = price * (1 + cfg["slippage"]) * (1 + cfg["fee_rate"])
                qty = min(d.qty, math.floor(acc.cash_a / unit / cfg["qty_step"]) * cfg["qty_step"])
                if qty >= cfg["min_qty"] and qty * price >= cfg["min_notional"]:
                    fill = acc.buy(price, qty, d.stop, d.take, now, cfg)
                    _log(logf, f"買い {fmt.qty(qty, cfg)} @ {fmt.price(fill, cfg)}  "
                               f"損切り {fmt.price(d.stop, cfg)} / 利確 {fmt.price(d.take, cfg)}")
    return price


def run(cfg, provider, base_capital, state_path, logf):
    acc = load_or_create(state_path, base_capital)
    _log(logf, f"{cfg['name']}（{cfg['symbol']}）の仮想売買を開始。止めるときは Ctrl+C")
    if acc.stopped:
        _log(logf, f"停止中です: {acc.stop_reason}。やり直すには reset を実行してください")
        return
    closed_notice = False
    try:
        while not acc.stopped:
            try:
                price = step(acc, cfg, provider, logf)
                acc.save(state_path)
                if price is None:
                    if not closed_notice:
                        _log(logf, "市場が閉まっています。開くまで待機します")
                        closed_notice = True
                else:
                    closed_notice = False
                    pos = f"保有 {fmt.qty(acc.position['qty'], cfg)}" if acc.position else "ノーポジション"
                    print(f"  現在値 {fmt.price(price, cfg)} / {pos} / 口座A {fmt.money(acc.equity(price), cfg)}",
                          flush=True)
            except (urllib.error.URLError, RuntimeError, TimeoutError, ValueError, KeyError) as e:
                _log(logf, f"エラー（次回再試行）: {e}")
            time.sleep(cfg["poll_seconds"])
    except KeyboardInterrupt:
        pass
    acc.save(state_path)
    _log(logf, "仮想売買を終了しました")


def status(cfg, provider, state_path):
    if not os.path.exists(state_path):
        return f"{cfg['name']}: まだ仮想売買の記録がありません。"
    acc = Account.load(state_path)
    try:
        price = provider.last_price()
    except Exception:
        price = acc.position["entry"] if acc.position else 0.0
    return summary(acc, price, cfg, f"{cfg['name']} 仮想売買の成績")

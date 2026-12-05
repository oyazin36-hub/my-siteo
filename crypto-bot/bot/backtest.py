"""過去データで仮想売買を再現する（バックテスト）。"""
from .account import Account, jst, summary
from .strategy import Indicators, evaluate_entry, trend_broken


def run(candles, cfg, verbose=False):
    acc = Account(cash_a=cfg["base_capital"], base_capital=cfg["base_capital"])
    ind = Indicators(candles, cfg)
    log = []

    def after_close(t, ts):
        log.append(f"{jst(ts):%m/%d %H:%M} 売り {t['reason']:<8} {t['exit']:>13,.0f}  損益 {t['pnl']:+8,.0f}円")
        moved = acc.sweep(ts, cfg)
        if moved:
            log.append(f"{jst(ts):%m/%d %H:%M} 口座Bへ {moved:,.0f}円（手数料 {cfg['withdraw_fee']}円）")
        if acc.check_floor(cfg):
            log.append(f"{jst(ts):%m/%d %H:%M} {acc.stop_reason}")

    for i in range(ind.warmup, len(candles)):
        if acc.stopped:
            break
        k = candles[i]
        p = acc.position
        if p:
            # 同じ足で損切りと利確の両方に届いた場合は、損切りを先とみなす（保守的）
            if k.o <= p["stop"]:
                after_close(acc.sell(k.o, k.ts, "損切り(窓)", cfg), k.ts)
            elif k.l <= p["stop"]:
                after_close(acc.sell(p["stop"], k.ts, "損切り", cfg), k.ts)
            elif k.h >= p["take"]:
                after_close(acc.sell(max(p["take"], k.o), k.ts, "利確", cfg), k.ts)
            elif trend_broken(ind, i):
                after_close(acc.sell(k.c, k.ts, "トレンド崩れ", cfg), k.ts)
            continue
        d = evaluate_entry(ind, i, acc.cash_a, cfg)
        if d.buy:
            fill = acc.buy(k.c, d.qty, d.stop, d.take, k.ts, cfg)
            log.append(f"{jst(k.ts):%m/%d %H:%M} 買い {d.qty:.4f}BTC @ {fill:,.0f}")
            if verbose:
                log.append(d.text())

    last = candles[-1].c
    first, end = jst(candles[0].ts), jst(candles[-1].ts)
    title = f"バックテスト結果 {first:%Y/%m/%d}〜{end:%Y/%m/%d}（価格 {candles[0].c:,.0f} → {last:,.0f}）"
    return acc, log, summary(acc, last, cfg, title)

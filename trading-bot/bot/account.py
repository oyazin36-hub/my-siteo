"""仮想の口座A（運用）と口座B（利益の移し先）。"""
import datetime as dt
import json
from dataclasses import dataclass, field

from .fmt import money

JST = dt.timezone(dt.timedelta(hours=9))


def jst(ts_ms):
    return dt.datetime.fromtimestamp(ts_ms / 1000, JST)


@dataclass
class Account:
    cash_a: float
    base_capital: float
    balance_b: float = 0.0
    withdraw_fees: float = 0.0
    position: dict = None  # {"qty", "entry", "stop", "take", "cost", "ts"}
    trades: list = field(default_factory=list)
    sweeps: list = field(default_factory=list)
    stopped: bool = False
    stop_reason: str = ""
    last_candle_ts: int = 0
    peak: float = 0.0  # 口座Aのこれまでの最高額

    # --- 売買 ---
    def buy(self, price, qty, stop, take, ts, cfg):
        fill = price * (1 + cfg["slippage"])
        cost = fill * qty * (1 + cfg["fee_rate"])
        if cost > self.cash_a + 1e-6:
            raise ValueError("口座Aの残高不足")
        self.cash_a -= cost
        self.position = {"qty": qty, "entry": fill, "stop": stop, "take": take, "cost": cost, "ts": ts}
        return fill

    def sell(self, price, ts, reason, cfg):
        p = self.position
        fill = price * (1 - cfg["slippage"])
        proceeds = fill * p["qty"] * (1 - cfg["fee_rate"])
        self.cash_a += proceeds
        t = {"open_ts": p["ts"], "close_ts": ts, "qty": p["qty"], "entry": p["entry"], "exit": fill,
             "pnl": proceeds - p["cost"], "reason": reason}
        self.trades.append(t)
        self.position = None
        return t

    # --- 元手を超えた分を口座Bへ（sweep_enabled が true のときだけ） ---
    def sweep(self, ts, cfg):
        excess = self.cash_a - self.base_capital
        if not cfg["sweep_enabled"] or self.position or excess < cfg["sweep_min"]:
            return 0.0
        fee = cfg["withdraw_fee"]
        self.cash_a -= excess
        self.balance_b += excess - fee
        self.withdraw_fees += fee
        self.sweeps.append({"ts": ts, "amount": excess, "fee": fee})
        return excess

    def check_floor(self, cfg):
        """最高額から max_drawdown 以上減ったら停止する。"""
        if self.position:
            return self.stopped
        self.peak = max(self.peak, self.base_capital, self.cash_a)
        floor = self.peak * (1 - cfg["max_drawdown"])
        if self.cash_a < floor:
            self.stopped = True
            self.stop_reason = (f"口座Aが最高額 {money(self.peak, cfg)}から{cfg['max_drawdown'] * 100:.0f}%以上減り、"
                                f"{money(floor, cfg)}を下回ったため停止")
        return self.stopped

    def equity(self, price):
        held = self.position["qty"] * price if self.position else 0.0
        return self.cash_a + held

    # --- 保存・読み込み ---
    def save(self, path):
        with open(path, "w", encoding="utf-8") as f:
            json.dump(self.__dict__, f, ensure_ascii=False, indent=1)

    @classmethod
    def load(cls, path):
        with open(path, encoding="utf-8") as f:
            return cls(**json.load(f))


def summary(acc, last_price, cfg, title):
    m = lambda x, sign=False: money(x, cfg, sign)  # noqa: E731
    trades = acc.trades
    wins = [t for t in trades if t["pnl"] > 0]
    gross = sum(t["pnl"] for t in trades)
    eq = acc.equity(last_price)
    lines = [f"===== {title} =====",
             f"取引回数      : {len(trades)} 回（勝ち {len(wins)} / 負け {len(trades) - len(wins)}）",
             f"勝率          : {len(wins) / len(trades) * 100:.1f}%" if trades else "勝率          : -",
             f"売買損益合計  : {m(gross, True)}（手数料込み）",
             f"口座A 評価額  : {m(eq)}" + ("（保有中）" if acc.position else ""),
             f"口座A 最高額  : {m(max(acc.peak, acc.base_capital, eq))}"]
    if cfg["sweep_enabled"] or acc.sweeps:
        lines.append(f"口座B 残高    : {m(acc.balance_b)}（移動 {len(acc.sweeps)} 回, 出金手数料 {m(acc.withdraw_fees)}）")
    lines.append(f"合計資産      : {m(eq + acc.balance_b)}（開始 {m(acc.base_capital)}, "
                 f"{(eq + acc.balance_b) / acc.base_capital * 100 - 100:+.1f}%）")
    if acc.stopped:
        lines.append(f"状態          : 停止（{acc.stop_reason}）")

    days = {}
    for t in trades:
        k = jst(t["close_ts"]).date()
        days[k] = days.get(k, 0.0) + t["pnl"]
    if days:
        yen = cfg.get("usd_jpy", 1) if cfg["currency"] == "USD" else 1
        hit = sum(1 for v in days.values() if v * yen >= cfg["daily_target_jpy"])
        lines += [f"取引のあった日: {len(days)} 日 / 平均 {m(sum(days.values()) / len(days), True)}/日 / "
                  f"最高 {m(max(days.values()), True)}",
                  f"目標（1日 {cfg['daily_target_jpy']:,} 円）達成日: {hit} 日"]
    return "\n".join(lines)

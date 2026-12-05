"""売買判断。買う前に3つのチェック（＝3度の思考）をすべて通す。"""
import math
from dataclasses import dataclass, field


def ema(values, period):
    k, out, cur = 2 / (period + 1), [], None
    for v in values:
        cur = v if cur is None else v * k + cur * (1 - k)
        out.append(cur)
    return out


def rsi(values, period):
    out = [None] * len(values)
    gain = loss = 0.0
    for i in range(1, len(values)):
        ch = values[i] - values[i - 1]
        g, lo = max(ch, 0.0), max(-ch, 0.0)
        if i <= period:
            gain += g / period
            loss += lo / period
            if i < period:
                continue
        else:
            gain = (gain * (period - 1) + g) / period
            loss = (loss * (period - 1) + lo) / period
        out[i] = 100.0 if loss == 0 else 100 - 100 / (1 + gain / loss)
    return out


def atr(candles, period):
    out, cur = [None] * len(candles), None
    for i in range(1, len(candles)):
        c, pc = candles[i], candles[i - 1].c
        tr = max(c.h - c.l, abs(c.h - pc), abs(c.l - pc))
        cur = tr if cur is None else (cur * (period - 1) + tr) / period
        if i >= period:
            out[i] = cur
    return out


class Indicators:
    def __init__(self, candles, cfg):
        closes = [c.c for c in candles]
        self.candles = candles
        self.ema_fast = ema(closes, cfg["ema_fast"])
        self.ema_slow = ema(closes, cfg["ema_slow"])
        self.rsi = rsi(closes, cfg["rsi_period"])
        self.atr = atr(candles, cfg["atr_period"])
        self.warmup = cfg["ema_slow"] * 2


@dataclass
class Decision:
    buy: bool
    checks: list = field(default_factory=list)  # (名前, 合否, 理由)
    qty: float = 0.0
    stop: float = 0.0
    take: float = 0.0

    def text(self):
        lines = [f"  {'○' if ok else '×'} 思考{i + 1} {name}: {why}" for i, (name, ok, why) in enumerate(self.checks)]
        lines.append("  → 判断: " + ("買う" if self.buy else "見送り"))
        return "\n".join(lines)


def _floor_step(x, step):
    return math.floor(x / step + 1e-9) * step


def evaluate_entry(ind, i, cash, cfg):
    """i 本目の足が確定した時点で、買うかどうかを3段階で判断する。"""
    d = Decision(False)
    if i < ind.warmup:
        d.checks.append(("データ準備", False, "指標の計算に必要な本数が足りない"))
        return d
    c = ind.candles[i].c
    ef, es, r, a = ind.ema_fast[i], ind.ema_slow[i], ind.rsi[i], ind.atr[i]

    # 思考1: 相場の方向（上昇トレンドのときだけ買う）
    ok1 = c > es and ef > es and ef > ind.ema_fast[i - 3]
    d.checks.append(("トレンド", ok1,
                     f"終値 {c:,.0f} / 短期平均 {ef:,.0f} / 長期平均 {es:,.0f}"
                     + ("（上昇中）" if ok1 else "（上昇トレンドではない）")))

    # 思考2: タイミング（買われすぎ・急騰直後は避ける）
    above = c / ef - 1
    ok2 = cfg["rsi_min"] <= r <= cfg["rsi_max"] and above <= cfg["max_above_ema_fast"]
    d.checks.append(("過熱感", ok2,
                     f"RSI {r:.1f}（{cfg['rsi_min']}〜{cfg['rsi_max']}が合格）/ 短期平均からの乖離 {above * 100:+.2f}%"))

    # 思考3: リスク（損切り幅が妥当で、1回の損失を資金の一定割合以内に抑えられるか）
    stop = c - cfg["stop_atr"] * a
    take = c + cfg["take_atr"] * a
    stop_pct = (c - stop) / c
    max_loss = cash * cfg["risk_per_trade"]
    per_unit_cost = c * (1 + cfg["slippage"]) * (1 + cfg["fee_rate"])
    qty = min(max_loss / (c - stop), cash / per_unit_cost)
    qty = _floor_step(qty, cfg["qty_step"])
    ok3 = cfg["stop_pct_min"] <= stop_pct <= cfg["stop_pct_max"] and qty >= cfg["min_qty"]
    why3 = (f"損切り {stop:,.0f}（-{stop_pct * 100:.2f}%）/ 利確 {take:,.0f} / "
            f"数量 {qty:.4f} / 想定最大損失 約{qty * (c - stop):,.0f}円（上限 {max_loss:,.0f}円）")
    if qty < cfg["min_qty"]:
        why3 += " ※最小注文数量に届かない"
    d.checks.append(("リスク", ok3, why3))

    d.buy = ok1 and ok2 and ok3
    d.qty, d.stop, d.take = qty, stop, take
    return d


def trend_broken(ind, i):
    """保有中に上昇トレンドが崩れたら手放す。"""
    return ind.candles[i].c < ind.ema_slow[i]

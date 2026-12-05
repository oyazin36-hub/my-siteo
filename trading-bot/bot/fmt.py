"""金額・価格の表示（円 / 米ドル）。"""


def money(x, cfg, sign=False):
    if cfg["currency"] == "JPY":
        return (f"{x:+,.0f}" if sign else f"{x:,.0f}") + "円"
    s = f"{abs(x):,.2f}"
    head = ("+" if x >= 0 else "-") if sign else ("-" if x < 0 else "")
    yen = x * cfg["usd_jpy"]
    return f"{head}${s}（約{yen:+,.0f}円）" if sign else f"{head}${s}（約{yen:,.0f}円）"


def price(x, cfg):
    return f"{x:,.{cfg['price_decimals']}f}"


def qty(x, cfg):
    return f"{x:.4f}{cfg['unit']}"

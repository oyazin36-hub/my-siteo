"""価格データの取得（bitbank の公開API。APIキー不要・読み取りのみ）。"""
import datetime as dt
import json
import math
import os
import random
import urllib.error
import urllib.request
from dataclasses import dataclass

BASE = "https://public.bitbank.cc"
HOUR_MS = 3_600_000


@dataclass
class Candle:
    ts: int  # 開始時刻（UNIXミリ秒, UTC）
    o: float
    h: float
    l: float
    c: float
    v: float


def _get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "paper-bot/1.0"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.load(r)


def fetch_day(pair, day):
    """指定日（UTC）の1時間足を取得。"""
    d = _get(f"{BASE}/{pair}/candlestick/1hour/{day:%Y%m%d}")
    if d.get("success") != 1:
        raise RuntimeError(f"bitbank API エラー: {d}")
    rows = d["data"]["candlestick"][0]["ohlcv"]
    return [Candle(int(r[5]), float(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[4])) for r in rows]


def fetch_history(pair, days, cache_dir=None):
    """直近 days 日分の1時間足。過去日の分はキャッシュに保存して再利用する。"""
    today = dt.datetime.now(dt.timezone.utc).date()
    out = []
    for i in range(days, -1, -1):
        day = today - dt.timedelta(days=i)
        path = os.path.join(cache_dir, f"{pair}_{day:%Y%m%d}.json") if cache_dir else None
        if path and day < today and os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                out += [Candle(**c) for c in json.load(f)]
            continue
        try:
            candles = fetch_day(pair, day)
        except (urllib.error.URLError, RuntimeError) as e:
            if day == today:
                continue  # 当日分はまだ無いことがある
            raise RuntimeError(f"{day} のデータ取得に失敗しました: {e}") from e
        if path and day < today:
            os.makedirs(cache_dir, exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                json.dump([c.__dict__ for c in candles], f)
        out += candles
    uniq = {c.ts: c for c in out}
    return [uniq[k] for k in sorted(uniq)]


def fetch_last_price(pair):
    d = _get(f"{BASE}/{pair}/ticker")
    if d.get("success") != 1:
        raise RuntimeError(f"bitbank API エラー: {d}")
    return float(d["data"]["last"])


def demo_history(days, seed=1, start_price=15_000_000.0):
    """動作確認用のダミー価格（ランダムな値動き）。実際の相場ではない。"""
    rnd = random.Random(seed)
    n = days * 24
    ts0 = int(dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc).timestamp() * 1000)
    price, drift, out = start_price, 0.0, []
    for i in range(n):
        if i % 120 == 0:
            drift = rnd.gauss(0, 0.0008)  # 数日ごとに相場の方向が変わる
        o = price
        c = o * math.exp(drift + rnd.gauss(0, 0.007))
        h = max(o, c) * (1 + abs(rnd.gauss(0, 0.003)))
        l = min(o, c) * (1 - abs(rnd.gauss(0, 0.003)))
        out.append(Candle(ts0 + i * HOUR_MS, o, h, l, c, rnd.uniform(1, 50)))
        price = c
    return out

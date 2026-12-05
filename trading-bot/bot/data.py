"""価格データの共通部分と、暗号資産（bitbank の公開API。APIキー不要・読み取りのみ）。"""
import datetime as dt
import json
import math
import os
import random
import urllib.error
import urllib.request
from dataclasses import dataclass

HOUR_MS = 3_600_000


@dataclass
class Candle:
    ts: int  # 開始時刻（UNIXミリ秒, UTC）
    o: float
    h: float
    l: float
    c: float
    v: float


def get_json(url, headers=None):
    req = urllib.request.Request(url, headers={"User-Agent": "paper-bot/1.0", **(headers or {})})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.load(r)


class Bitbank:
    BASE = "https://public.bitbank.cc"

    def __init__(self, cfg):
        self.pair = cfg["symbol"]

    def _day(self, day):
        d = get_json(f"{self.BASE}/{self.pair}/candlestick/1hour/{day:%Y%m%d}")
        if d.get("success") != 1:
            raise RuntimeError(f"bitbank API エラー: {d}")
        rows = d["data"]["candlestick"][0]["ohlcv"]
        return [Candle(int(r[5]), float(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[4])) for r in rows]

    def fetch_history(self, days, cache_dir=None):
        """直近 days 日分の1時間足。過去日の分はキャッシュに保存して再利用する。"""
        today = dt.datetime.now(dt.timezone.utc).date()
        out = []
        for i in range(days, -1, -1):
            day = today - dt.timedelta(days=i)
            path = os.path.join(cache_dir, f"{self.pair}_{day:%Y%m%d}.json") if cache_dir else None
            if path and day < today and os.path.exists(path):
                with open(path, encoding="utf-8") as f:
                    out += [Candle(**c) for c in json.load(f)]
                continue
            try:
                candles = self._day(day)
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

    def last_price(self):
        d = get_json(f"{self.BASE}/{self.pair}/ticker")
        if d.get("success") != 1:
            raise RuntimeError(f"bitbank API エラー: {d}")
        return float(d["data"]["last"])

    def is_open(self):
        return True  # 暗号資産は24時間365日


def demo_history(days, cfg, seed=1):
    """動作確認用のダミー価格（ランダムな値動き）。実際の相場ではない。"""
    rnd = random.Random(seed)
    vol = cfg["demo_vol"]
    ts0 = int(dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc).timestamp() * 1000)
    price, drift, out = cfg["demo_start_price"], 0.0, []
    for i in range(days * cfg["demo_bars_per_day"]):
        if i % 120 == 0:
            drift = rnd.gauss(0, vol / 9)  # ときどき相場の方向が変わる
        o = price
        c = o * math.exp(drift + rnd.gauss(0, vol))
        h = max(o, c) * (1 + abs(rnd.gauss(0, vol / 2.5)))
        l = min(o, c) * (1 - abs(rnd.gauss(0, vol / 2.5)))
        out.append(Candle(ts0 + i * HOUR_MS, o, h, l, c, rnd.uniform(1, 50)))
        price = c
    return out

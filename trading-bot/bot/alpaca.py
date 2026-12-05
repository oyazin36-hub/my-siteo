"""米国株の価格データ（Alpaca のAPI。読み取りのみで、注文は出さない）。

APIキーは環境変数 APCA_API_KEY_ID / APCA_API_SECRET_KEY か、
alpaca_keys.json（alpaca_keys.sample.json をコピーして作る）から読む。
"""
import datetime as dt
import json
import os
import urllib.parse

from .data import HOUR_MS, Candle, get_json

DATA = "https://data.alpaca.markets"
PAPER = "https://paper-api.alpaca.markets"


def load_keys(base_dir):
    key, secret = os.environ.get("APCA_API_KEY_ID"), os.environ.get("APCA_API_SECRET_KEY")
    path = os.path.join(base_dir, "alpaca_keys.json")
    if not (key and secret) and os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            k = json.load(f)
        key, secret = k.get("key_id"), k.get("secret_key")
    if not key or not secret or "ここに" in key:
        raise RuntimeError("Alpaca のAPIキーがありません。README の「米国株の準備」を見て alpaca_keys.json を作ってください")
    return {"APCA-API-KEY-ID": key, "APCA-API-SECRET-KEY": secret}


def _ny_offset_hours(t):
    """ニューヨークの時差（夏時間：3月第2日曜〜11月第1日曜は -4、それ以外は -5）。"""
    y = t.year
    mar1 = dt.datetime(y, 3, 1, tzinfo=dt.timezone.utc)
    nov1 = dt.datetime(y, 11, 1, tzinfo=dt.timezone.utc)
    start = mar1 + dt.timedelta(days=(6 - mar1.weekday()) % 7 + 7, hours=7)  # 2:00 EST = 7:00 UTC
    end = nov1 + dt.timedelta(days=(6 - nov1.weekday()) % 7, hours=6)  # 2:00 EDT = 6:00 UTC
    return -4 if start <= t < end else -5


def regular_session(ts_ms):
    """通常取引時間（9:30〜16:00）を含む1時間足か（足の開始が現地 9時〜15時）。"""
    t = dt.datetime.fromtimestamp(ts_ms / 1000, dt.timezone.utc)
    local = t + dt.timedelta(hours=_ny_offset_hours(t))
    return local.weekday() < 5 and 9 <= local.hour <= 15


class Alpaca:
    def __init__(self, cfg, base_dir):
        self.symbol = cfg["symbol"]
        self.feed = cfg.get("feed", "iex")
        self.headers = load_keys(base_dir)

    def fetch_history(self, days, cache_dir=None):
        start = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
        params = {"timeframe": "1Hour", "start": start, "limit": 10000, "feed": self.feed, "adjustment": "split"}
        out, token = [], None
        while True:
            if token:
                params["page_token"] = token
            d = get_json(f"{DATA}/v2/stocks/{self.symbol}/bars?{urllib.parse.urlencode(params)}", self.headers)
            for b in d.get("bars") or []:
                ts = int(dt.datetime.fromisoformat(b["t"].replace("Z", "+00:00")).timestamp() * 1000)
                if regular_session(ts):
                    out.append(Candle(ts, float(b["o"]), float(b["h"]), float(b["l"]), float(b["c"]), float(b["v"])))
            token = d.get("next_page_token")
            if not token:
                break
        if not out:
            raise RuntimeError(f"{self.symbol} の価格データが取得できませんでした（銘柄コードを確認してください）")
        return out

    def last_price(self):
        d = get_json(f"{DATA}/v2/stocks/{self.symbol}/trades/latest?feed={self.feed}", self.headers)
        return float(d["trade"]["p"])

    def is_open(self):
        return bool(get_json(f"{PAPER}/v2/clock", self.headers)["is_open"])


__all__ = ["Alpaca", "HOUR_MS", "regular_session"]

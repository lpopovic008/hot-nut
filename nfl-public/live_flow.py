#!/usr/bin/env python3
"""What people picked DURING games, minute by minute, from every Kalshi purchase. Each purchase counts once, whatever its price or size.
Saves nfl-public/live/<game>.csv: minute, picks on home, picks on away, home price (last), picks on over, picks on under. Read only, can't bet.
python3 live_flow.py --season 2026 --week 16"""
import argparse, csv, io, json, os, threading, time, urllib.error, urllib.parse, urllib.request
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from zoneinfo import ZoneInfo
p = argparse.ArgumentParser(description=__doc__); p.add_argument("--season", default="2026"); p.add_argument("--week", default="16"); p.add_argument("--out", default="nfl-public/live"); a = p.parse_args()
BASE = "https://external-api.kalshi.com/trade-api/v2"; num = lambda v: float(v or 0); lock = threading.Lock(); nxt = [0.]
ts = lambda s: datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()


def get(path, **q):
    for k in range(9):
        with lock: w = max(nxt[0], time.time()); nxt[0] = w + .09
        time.sleep(max(0, w - time.time()))
        try:
            with urllib.request.urlopen(f"{BASE}{path}?{urllib.parse.urlencode(q)}", timeout=40) as r: return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 404: return {}
            if e.code != 429 and e.code < 500: raise
        except (urllib.error.URLError, TimeoutError, ConnectionError): pass
        time.sleep(min(20, 2 ** k / 2))
    raise RuntimeError("no answer: " + path)


cut = max([ts(v) for k, v in get("/historical/cutoff").items() if "trade" in k and isinstance(v, str)] or [0])


def picks(t, lo, hi):
    """One row per purchase: (time, side bought, yes price). Pieces of one order share a time and side."""
    o = {}
    for path in (["/historical/trades"] if lo < cut else []) + (["/markets/trades"] if hi >= cut else []):
        cur = None
        while True:
            d = get(path, ticker=t, min_ts=int(lo), max_ts=int(hi), limit=1000, **({"cursor": cur} if cur else {}))
            for x in d.get("trades") or []: o[x["created_time"], x.get("taker_outcome_side") or x.get("taker_side")] = num(x["yes_price_dollars"])
            cur = d.get("cursor")
            if not cur: break
    return [(ts(k[0]), k[1], v) for k, v in o.items()]


def lines(ev):
    o = set()
    for path in ("/markets", "/historical/markets"):
        d = get(path, event_ticker=ev, limit=500); o |= {m["ticker"] for m in d.get("markets") or []}
    return o


with urllib.request.urlopen("https://raw.githubusercontent.com/nflverse/nfldata/master/data/games.csv", timeout=60) as f: G = list(csv.DictReader(io.StringIO(f.read().decode())))
FIX = {"JAX": "JAC", **({"LA": "LAR"} if a.season == "2026" else {})}


def one(x):
    h, w = (FIX.get(x[k], x[k]) for k in ("home_team", "away_team")); kick = datetime.fromisoformat(f"{x['gameday']}T{x['gametime']}").replace(tzinfo=ZoneInfo("America/New_York"))
    tag = kick.strftime("%y%b%d").upper() + w + h; lo = kick.timestamp(); hi = lo + 4.5 * 3600; M = defaultdict(lambda: [0, 0, "", 0, 0]); last = {}
    for t in (h, w):
        for s, side, y in picks(f"KXNFLGAME-{tag}-{t}", lo, hi):
            m = M[int((s - lo) // 60)]; m[0 if (side == "yes") == (t == h) else 1] += 1
            if t == h and s >= last.get(int((s - lo) // 60), 0): last[int((s - lo) // 60)] = s; m[2] = y
    n = 0
    for t in lines("KXNFLTOTAL-" + tag):
        for s, side, y in picks(t, lo, hi): M[int((s - lo) // 60)][3 if side == "yes" else 4] += 1; n += 1
    with open(f"{a.out}/{x['game_id']}.csv", "w", newline="") as f:
        c = csv.writer(f); c.writerow("minute home_picks away_picks home_price over_picks under_picks".split()); c.writerows([k, *v] for k, v in sorted(M.items()))
    return x["game_id"], sum(v[0] + v[1] for v in M.values()), n


os.makedirs(a.out, exist_ok=True); T = [x for x in G if x["season"] == a.season and x["week"] == a.week and x["home_score"]]
with ThreadPoolExecutor(6) as ex:
    for x, f in [(x, ex.submit(one, x)) for x in T]:
        try: print(*f.result(), flush=True)
        except Exception as e: print("failed", x["game_id"], repr(e), flush=True)

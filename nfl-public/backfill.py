#!/usr/bin/env python3
"""Backtest data: who was on the over before every past NFL game Kalshi still has trades for. Reads public data only, can't bet.
Same count as public.py: every purchase in the 24 hours before kickoff, on total lines trading at 35-65 cents.
Team-vs-team bets are pulled only for games where the last winner won by 14+ and is favored again.
python3 backfill.py --seasons 2025,2026 --limit 3"""
import argparse, csv, io, json, math, os, threading, time, urllib.error, urllib.parse, urllib.request
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

p = argparse.ArgumentParser(description=__doc__); p.add_argument("--seasons", default="2025,2026"); p.add_argument("--limit", type=int, default=0)
p.add_argument("--missing", action="store_true", help="only pull games that are absent or empty in --out, and keep the rest"); p.add_argument("--out", default="nfl-public/history.csv"); a = p.parse_args()
BASE = "https://external-api.kalshi.com/trade-api/v2"; num = lambda v: float(v or 0); lock = threading.Lock(); nxt = [0.]; now = time.time()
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


CUT = get("/historical/cutoff"); print("cutoff:", CUT); cut = max([ts(v) for k, v in CUT.items() if "trade" in k and isinstance(v, str)] or [0])


def bets(t, lo, hi):
    o = defaultdict(lambda: [0., 0.]); last = (0, None); seen = set()
    for path in (["/historical/trades"] if lo < cut else []) + (["/markets/trades"] if hi >= cut else []):
        cur = None
        while True:
            d = get(path, ticker=t, min_ts=int(lo), max_ts=int(hi), limit=1000, **({"cursor": cur} if cur else {}))
            for x in d.get("trades") or []:
                if x.get("trade_id") in seen: continue
                seen.add(x.get("trade_id") or len(seen))
                s = x.get("taker_outcome_side") or x.get("taker_side"); y = num(x["yes_price_dollars"]); n = num(x["count_fp"]); k = o[x["created_time"], s]
                k[0] += n; k[1] += n * (y if s == "yes" else 1 - y); last = max(last, (ts(x["created_time"]), y), key=lambda z: z[0])
            cur = d.get("cursor")
            if not cur: break
    return [(k[1], v[1]) for k, v in o.items()], last[1]


def shares(x, side="yes"):
    m = [i for i in x if i[1] < 5000]; f = lambda y: sum(d for s, d in y if s == side) / max(1e-9, sum(d for _, d in y))
    return [len(x), round(sum(s == side for s, _ in x) / len(x), 4), round(f(x), 4), round(f(m), 4) if m else ""] if x else [0, "", "", ""]


with urllib.request.urlopen("https://raw.githubusercontent.com/nflverse/nfldata/master/data/games.csv", timeout=60) as f: G = list(csv.DictReader(io.StringIO(f.read().decode())))
FIX = {"SD": "LAC", "STL": "LA", "OAK": "LV", "JAX": "JAC"}
for x in G: x["h"], x["a"] = FIX.get(x["home_team"], x["home_team"]), FIX.get(x["away_team"], x["away_team"])
prev = {}; todo = []
for x in sorted(G, key=lambda x: x["gameday"]):
    k = frozenset((x["h"], x["a"])); l = prev.get(k)
    if x["home_score"] and x["season"] in a.seasons.split(",") and x["total_line"]:
        side = ""
        if l:
            m = num(l["home_score"]) - num(l["away_score"]); w = l["h"] if m > 0 else l["a"]
            if abs(m) >= 14 and num(x["spread_line"]) and (x["h"] if num(x["spread_line"]) > 0 else x["a"]) == w: side = w
        todo.append((x, side))
    if x["home_score"]: prev[k] = x
old = {r["game_id"]: list(r.values()) for r in csv.DictReader(open(a.out))} if a.missing else {}
if a.missing: todo = [j for j in todo if j[0]["game_id"] not in old or old[j[0]["game_id"]][2] == "0"]
if a.limit: todo = todo[:a.limit] + todo[-a.limit:]


def one(j):
    r = pull(j)
    if r[2] or "LA" not in (j[0]["h"], j[0]["a"]): return r
    x = dict(j[0]); lar = lambda t: "LAR" if t == "LA" else t; x["h"], x["a"] = lar(x["h"]), lar(x["a"])   # Kalshi's Rams code became LAR in 2026
    return pull((x, lar(j[1])))


def pull(j):
    x, side = j; kick = datetime.fromisoformat(f"{x['gameday']}T{x['gametime'] or '13:00'}").replace(tzinfo=ZoneInfo("America/New_York")); hi = kick.timestamp(); lo = hi - 86400
    tag = kick.strftime("%y%b%d").upper() + x["a"] + x["h"]; X = []; L = []; c = math.floor(num(x["total_line"]))
    for n in range(c - 5, c + 7):                       # ticker number = line rounded up, e.g. 43 is the 42.5 line
        b, price = bets(f"KXNFLTOTAL-{tag}-{n}", lo, hi)
        if b and .35 <= price <= .65: X += b; L.append(n - .5)
    S = []
    if side:
        for t in (x["h"], x["a"]): b, _ = bets(f"KXNFLGAME-{tag}-{t}", lo, hi); S += [("yes" if (s == "yes") == (t == side) else "no", d) for s, d in b]
    return [x["game_id"], tag, *shares(X), " ".join(map(str, L)), side, *shares(S)]


os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True); R = []; bad = 0
with ThreadPoolExecutor(6) as ex:
    F = [(j, ex.submit(one, j)) for j in todo]
    for i, (j, f) in enumerate(F):
        try: R.append(f.result())
        except Exception as e: bad += 1; print("failed", j[0]["game_id"], e)
        if i % 25 == 0: print(i, "of", len(F), R[-1] if R else "", flush=True)
if a.missing: old.update({r[0]: r for r in R}); R = list(old.values()); [r.__setitem__(2, int(r[2])) for r in R]
with open(a.out, "w", newline="") as f:
    w = csv.writer(f); w.writerow("game_id kalshi_tag total_bets over_bets_share over_dollar_share over_dollar_share_small lines last_winner side_bets winner_bets_share winner_dollar_share winner_dollar_share_small".split()); w.writerows(R)
print(f"{len(R)} games, {sum(r[2] > 0 for r in R)} with total bets, {sum(r[2] >= 200 for r in R)} with 200+, {bad} failed, {time.time()-now:.0f}s")

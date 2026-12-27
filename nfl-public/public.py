#!/usr/bin/env python3
"""Where is the public on an NFL game? Counts EVERY Kalshi purchase in the 24 hours before now (or before kickoff if it started).
No key, no login, can't bet.     python3 public.py            every NFL game in the next 36 hours
                                 python3 public.py JAC DAL    one game          --hours 48   a longer window
It also checks Luka's theory: extreme last meeting + today's line is extreme the same way + the public is on it = bet the other side (paper only)."""
import argparse, csv, io, json, time, urllib.error, urllib.parse, urllib.request
from collections import defaultdict
from datetime import datetime

p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
p.add_argument("teams", nargs="*"); p.add_argument("--hours", type=float, default=24)
p.add_argument("--base", default="https://external-api.kalshi.com/trade-api/v2"); a = p.parse_args()
num = lambda v: float(v or 0); ts = lambda s: datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp(); now = time.time()


def get(path, **q):
    for k in range(7):
        time.sleep(.12)
        try:
            with urllib.request.urlopen(f"{a.base}{path}?{urllib.parse.urlencode(q)}", timeout=30) as r: return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code != 429 and e.code < 500: raise SystemExit(f"Kalshi said {e.code} for {path}")
        except (urllib.error.URLError, TimeoutError): pass
        time.sleep(2 ** k / 2)
    raise SystemExit("Kalshi isn't answering. Try again in a minute.")


def pages(path, name, **q):
    cur = None
    while True:
        d = get(path, **q, **({"cursor": cur} if cur else {})); yield from d.get(name) or []
        cur = d.get("cursor")
        if not cur: return


def bets(ticker, lo, hi):
    """All purchases, with the pieces of one order (same moment, same side) joined into one bet."""
    o = defaultdict(lambda: [0., 0.])
    for t in pages("/markets/trades", "trades", ticker=ticker, min_ts=int(lo), max_ts=int(hi), limit=1000):
        side = t.get("taker_outcome_side") or t["taker_side"]; n = num(t["count_fp"]); y = num(t["yes_price_dollars"])
        x = o[ticker, t["created_time"], side]; x[0] += n; x[1] += n * (y if side == "yes" else 1 - y)
    return [(k[2], v[1]) for k, v in o.items()]


def show(name, A, B, x):
    """x = list of (True if on A, dollars)"""
    if not x: return print(f"  {name}: no bets yet")
    line = lambda y: (sum(s for s, _ in y) / len(y), sum(d for s, d in y if s) / max(1e-9, sum(d for _, d in y)))
    big = [i for i in x if i[1] >= 5000]; small = [i for i in x if i[1] < 5000]; b, d = line(x)
    SHARE[name.split()[0]] = b, len(x)
    print(f"  {name}: {len(x):,} bets, ${sum(i[1] for i in x):,.0f}\n    Bets    {b:>4.0%} {A} / {1-b:.0%} {B}\n    Dollars {d:>4.0%} {A} / {1-d:.0%} {B}")
    if big and small: print(f"    Without bets of $5,000+ ({len(big)}): dollars {line(small)[1]:.0%} {A} / {1-line(small)[1]:.0%} {B}")


SHARE = {}
try:
    with urllib.request.urlopen("https://raw.githubusercontent.com/nflverse/nfldata/master/data/games.csv", timeout=60) as f: GAMES = list(csv.DictReader(io.StringIO(f.read().decode())))
except Exception as e: GAMES = []; print(f"Couldn't load past games ({e}), so the theory check is skipped.")
FIX = {"JAX": "JAC", "SD": "LAC", "STL": "LAR", "LA": "LAR", "OAK": "LV"}
for x in GAMES: x["home_team"], x["away_team"] = FIX.get(x["home_team"], x["home_team"]), FIX.get(x["away_team"], x["away_team"])


def theory(A, B, kick):
    """A total counts at 60+ or 27 or less last time AND today's total 3+ points above (or below) what these two teams' games are usually lined at this season. A side counts at a 14+ point win, favored again. The public is on it at 65%+ of bets, same bar for over, under and side."""
    M = [x for x in GAMES if {x["home_team"], x["away_team"]} == {A, B}]; day = lambda x: ts(x["gameday"] + "T17:00:00+00:00")
    T = [x for x in M if abs(day(x) - kick) < 2 * 86400]; L = [x for x in M if x["home_score"] and day(x) < kick - 2 * 86400]
    if not T or not L or not T[0]["spread_line"] or not T[0]["total_line"]: return print("  THEORY: no line or last meeting on file")
    t, l = T[0], L[-1]; h, w = num(l["home_score"]), num(l["away_score"]); pts, mar = h + w, abs(h - w); win = l["home_team"] if h > w else l["away_team"]
    sp, tot = num(t["spread_line"]), num(t["total_line"]); fav = t["home_team"] if sp > 0 else t["away_team"]
    own = [[num(x["total_line"]) for x in GAMES if x["season"] == t["season"] and x["total_line"] and c in (x["home_team"], x["away_team"]) and day(x) < kick - 2 * 86400] for c in (A, B)]
    usual = sum(sum(o) / len(o) for o in own) / 2 if min(map(len, own)) >= 3 else None; off = tot - usual if usual else 0
    print(f"  LAST TIME ({l['gameday']}): {l['away_team']} {w:.0f}, {l['home_team']} {h:.0f}. Now {fav} -{abs(sp):g}, total {tot:g}")
    if usual: print(f"  USUAL TOTAL for these teams: {usual:.1f}. Today is {abs(off):.1f} {'above' if off >= 0 else 'below'}")
    ov, n = SHARE.get("TOTAL", (.5, 0)); sa = SHARE.get("WINNER", (.5, 0))[0]; on = sa if win == A else 1 - sa; dog = B if win == A else A
    C = []
    if pts >= 60 and off >= 3: C.append((f"UNDER {tot:g}", f"{ov:.0%} of bets on the over, needs 65%", ov >= .65 and n >= 200, n))
    if pts <= 27 and off <= -3: C.append((f"OVER {tot:g}", f"{1-ov:.0%} of bets on the under, needs 65%", ov <= .35 and n >= 200, n))
    if mar >= 14 and fav == win: C.append((f"{dog} +{abs(sp):g}", f"{on:.0%} of bets on {win}, needs 65%", on >= .65, 999))
    for bet, why, ok, k in C: print(f"  THEORY: {'FITS, paper bet' if ok else 'public part fails for'} {bet} ({why}{', too few bets yet' if k < 200 else ''})")
    if not C: print("  THEORY: last meeting wasn't extreme, or today's line isn't extreme the same way")
    if time.time() - day(l) > 400 * 86400 and C: print("  Note: that last meeting is over a year old, outside our backtest.")


W = defaultdict(list)
for m in pages("/markets", "markets", series_ticker="KXNFLGAME", status="open", limit=200): W[m["event_ticker"].split("-", 1)[1]].append(m)
want = [FIX.get(t.upper(), t.upper()) for t in a.teams]; n = 0
for g, ms in sorted(W.items(), key=lambda k: k[1][0].get("expected_expiration_time") or ""):
    end = ms[0].get("expected_expiration_time"); kick = ts(end) - 3 * 3600 if end else now
    teams = [m["ticker"].rsplit("-", 1)[1] for m in ms]
    if (want and not all(t in teams for t in want)) or (not want and not now - 4 * 3600 < kick < now + 36 * 3600) or len(ms) != 2: continue
    n += 1; SHARE.clear(); hi = min(now, kick); lo = hi - a.hours * 3600; A, B = teams
    print(f"\n{A} vs {B}   ({a.hours:g} hours up to {'now' if hi == now else 'about kickoff'})")
    # buying YES on one team or NO on the other is the same bet
    show("WINNER", A, B, [((s == "yes") == (m["ticker"].endswith("-" + A)), d) for m in ms for s, d in bets(m["ticker"], lo, hi)])
    tot = list(pages("/markets", "markets", event_ticker="KXNFLTOTAL-" + g, limit=200)); X = []; used = []
    for m in tot:
        if num(m.get("volume_fp")) == 0: continue
        c = get(f"/series/KXNFLTOTAL/markets/{m['ticker']}/candlesticks", start_ts=int(hi - 86400), end_ts=int(hi), period_interval=60).get("candlesticks") or []
        q = [(num((k.get("yes_bid") or {}).get("close_dollars")), num((k.get("yes_ask") or {}).get("close_dollars"))) for k in c]
        b, k = q[-1] if q and q[-1][1] else (num(m.get("yes_bid_dollars")), num(m.get("yes_ask_dollars")))
        price = (b + k) / 2
        if k - b > .2 or not .35 <= price <= .65: continue      # far-off line, or a wide gap: nobody is really pricing it
        used.append((abs(price - .5), num(m.get("floor_strike")))); X += [(s == "yes", d) for s, d in bets(m["ticker"], lo, hi)]
    show(f"TOTAL (about {min(used)[1]:g})" if used else "TOTAL", "OVER", "UNDER", X)
    if used: print(f"    Lines counted: {', '.join(f'{k:g}' for k in sorted(u[1] for u in used))}. Far-off lines are left out.")
    theory(A, B, kick)
print("" if n else "No matching games. Kalshi uses codes like JAC, LAR, LAC, LV, NYG, WAS.")

"""Economy pilot (approved: ~200 pages): vlr economy tab for 2025 Stage 2 (all regions) + Esports World Cup 2025.

200 matches, Jul-Aug 2025 (training seasons only; 2026 untouched). One page per match:
  /{id}/{slug}/?game=all&tab=economy
Uses research.vlr_fetch (cached, ledgered, >= 2.5 s between live requests). Hard cap: 200 live requests in
this run (cache hits are free).

Parsed per round, per map (data-game-id = map_results.game_id):
  round, t1/t2 loadout value (k credits, from the cell title), t1/t2 buy class (vlr: bp = pistol,
  b1 = eco, b2 = semi, b3 = full), winner (1/2), winner side (t = attack, ct = defence).
Output: research/cache/economy_pilot.json (gitignored; derived from vlr pages, kept out of the public repo).

Usage: python -m research.fetch_economy [--dry-run]
"""
from __future__ import annotations

import argparse
import json
import re
import sqlite3
from pathlib import Path

from research import vlr_fetch as V

ROOT = Path(__file__).resolve().parent
DB = ROOT.parent / "data" / "valorant_stats.db"
OUT = ROOT / "cache" / "economy_pilot.json"
EVENTS = ("vct-2025-americas-stage-2", "vct-2025-emea-stage-2", "vct-2025-pacific-stage-2",
          "vct-2025-china-stage-2", "esports-world-cup-2025")
CAP = 200

GAME = re.compile(r'<div class="vm-stats-game[^"]*"\s+data-game-id="(\d+)"')
COL = re.compile(r'<div class="vlr-rounds-row-col">(.*?)(?=<div class="vlr-rounds-row-col|</div></div></div></div>)', re.S)
CELL = re.compile(r'<div class="ecc-c mod-t([12])" title="([\d.]+)k"><div class="ecc-sq ([^"]*)"')


def parse(html: str) -> dict[int, list[dict]]:
    out: dict[int, list[dict]] = {}
    starts = [(m.start(), int(m.group(1))) for m in GAME.finditer(html)]
    for i, (pos, gid) in enumerate(starts):
        block = html[pos: starts[i + 1][0] if i + 1 < len(starts) else len(html)]
        rounds = []
        for col in COL.findall(block):
            cells = {int(t): (float(v), cls.split()) for t, v, cls in CELL.findall(col)}
            if set(cells) != {1, 2}:
                continue
            r: dict = {"round": len(rounds) + 1}
            for t in (1, 2):
                v, cls = cells[t]
                r[f"t{t}_k"] = v
                r[f"t{t}_buy"] = next((c[4:] for c in cls if c in ("mod-bp", "mod-b1", "mod-b2", "mod-b3")), None)
                if "mod-win" in cls:
                    r["winner"] = t
                    r["win_side"] = "atk" if "mod-t" in cls else "def" if "mod-ct" in cls else None
            if "winner" in r:
                rounds.append(r)
        if rounds:
            out[gid] = rounds
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    con = sqlite3.connect(DB)
    q = f"""SELECT r.match_id, r.match_url FROM research_matches r JOIN events e USING(event_id)
            WHERE e.slug IN ({','.join('?' * len(EVENTS))}) ORDER BY r.date_utc"""
    ms = con.execute(q, EVENTS).fetchall()
    games = {mid: [g for g, in con.execute("SELECT game_id FROM map_results WHERE match_id=?", (mid,))] for mid, _ in ms}
    print(f"{len(ms)} matches, {sum(not V.cached(u + '/?game=all&tab=economy') for _, u in ms)} not cached")
    if a.dry_run:
        return
    budget = V.live_requests_used() + CAP
    res = json.loads(OUT.read_text()) if OUT.exists() else {}
    for i, (mid, url) in enumerate(ms[:CAP]):
        html = V.get(url + "/?game=all&tab=economy", budget=budget)
        parsed = parse(html)
        res[str(mid)] = {str(g): parsed[g] for g in games[mid] if g in parsed}
        if (i + 1) % 25 == 0:
            OUT.write_text(json.dumps(res))
            print(f"{i + 1}/{len(ms)}", flush=True)
    OUT.write_text(json.dumps(res))
    n_maps = sum(len(v) for v in res.values())
    n_exp = sum(len(games[mid]) for mid, _ in ms[:CAP])
    print(f"done: {len(res)} matches, {n_maps}/{n_exp} maps parsed")


if __name__ == "__main__":
    main()

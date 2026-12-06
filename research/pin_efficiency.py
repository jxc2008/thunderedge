"""EXPLORATORY: how efficient is the Pinnacle close? No new requests (cached OddsPapi histories).

2026 tier-1 matches with a Pinnacle history; close = last active record before start, de-vigged
(mult / power / Shin). Outcome = series winner from vlr. Reports, with event-clustered 95% CIs:
  - log loss and Brier of the close vs a coin flip;
  - calibration: logit P(A wins) = a + b * logit(p_close)  (b = 1, a = 0 if calibrated);
  - reliability by close-probability bucket (favourite's side).
Also writes cache/pin_close_2026_shin.json (gitignored) = Shin close P(team1) by match_id.
Usage: python -m research.pin_efficiency
"""
from __future__ import annotations

import json

import numpy as np

from research import devig_robust as DR
from research import stale_hist as SH
from research import stale_hist3 as S3

OUT = SH.H.ROOT / "out" / "pin_efficiency.json"
EPS = 1e-6
BUCKETS = ((0.5, 0.6), (0.6, 0.7), (0.7, 0.8), (0.8, 0.9), (0.9, 1.0))


def lg(p):
    p = np.clip(np.asarray(p, float), EPS, 1 - EPS)
    return np.log(p / (1 - p))


def logit_fit(x: np.ndarray, y: np.ndarray) -> tuple[float, float]:
    X = np.column_stack([np.ones_like(x), x])
    w = np.zeros(2)
    for _ in range(50):
        p = 1 / (1 + np.exp(-X @ w))
        g = X.T @ (y - p)
        H = X.T @ (X * (p * (1 - p))[:, None]) + 1e-9 * np.eye(2)
        w = w + np.linalg.solve(H, g)
    return float(w[0]), float(w[1])


def rows_for(ms, pin) -> list[dict]:
    out = []
    for m in ms:
        s = pin.get(m["match_id"])
        if s is None:
            continue
        p = S3.pin_close(s, m["start"])
        if p is None:
            continue
        out.append({"event": m["event"], "match_id": m["match_id"], "p": p, "y": m["y"]})
    return out


def ll(rs):
    p = np.clip([r["p"] for r in rs], EPS, 1 - EPS)
    y = np.array([r["y"] for r in rs])
    return float(np.mean(-(y * np.log(p) + (1 - y) * np.log(1 - p))))


def brier(rs):
    return float(np.mean([(r["p"] - r["y"]) ** 2 for r in rs]))


def slope(rs):
    return logit_fit(lg([r["p"] for r in rs]), np.array([r["y"] for r in rs]))[1]


def intercept(rs):
    return logit_fit(lg([r["p"] for r in rs]), np.array([r["y"] for r in rs]))[0]


def summarize(rs: list[dict]) -> dict:
    fav = [{**r, "pf": max(r["p"], 1 - r["p"]), "yf": r["y"] if r["p"] >= 0.5 else 1 - r["y"]} for r in rs]
    rel = {}
    for lo, hi in BUCKETS:
        b = [r for r in fav if lo <= r["pf"] < hi]
        rel[f"{lo:.1f}-{hi:.1f}"] = {"n": len(b), "mean_p": float(np.mean([r["pf"] for r in b])) if b else None,
                                     "win_rate": SH.boot(b, lambda x: float(np.mean([r["yf"] for r in x])))}
    return {"n": len(rs), "n_events": len({r["event"] for r in rs}),
            "log_loss": SH.boot(rs, ll), "brier": SH.boot(rs, brier),
            "calib_slope_b": SH.boot(rs, slope), "calib_intercept_a": SH.boot(rs, intercept),
            "reliability_fav": rel}


def main() -> None:
    ms, pin_mult, _ = SH.load_all()
    pins = {"mult": pin_mult, "power": DR.pin_series(ms, "power"), "shin": DR.pin_series(ms, "shin")}
    res = {"label": "EXPLORATORY — Pinnacle close efficiency vs 2026 outcomes; no new requests",
           "coin_flip_log_loss": float(np.log(2))}
    for k, pin in pins.items():
        res[k] = summarize(rows_for(ms, pin))
    OUT.write_text(json.dumps(res, indent=1))
    # local-only (gitignored cache; derived from OddsPapi data): Shin close P(team1) per match, for the
    # pricing repo's strength timeline benchmark
    (SH.H.CACHE / "pin_close_2026_shin.json").write_text(json.dumps(
        {str(r["match_id"]): r["p"] for r in rows_for(ms, pins["shin"])}))
    for k in pins:
        r = res[k]
        f = {x: (round(r[x]["est"], 4), round(r[x]["lo"], 4), round(r[x]["hi"], 4))
             for x in ("log_loss", "brier", "calib_slope_b", "calib_intercept_a")}
        print(k, r["n"], r["n_events"], f)
        for b, v in r["reliability_fav"].items():
            w = v["win_rate"]
            print("  ", b, v["n"], v["mean_p"] and round(v["mean_p"], 3),
                  w.get("est") and (round(w["est"], 3), round(w["lo"], 3), round(w["hi"], 3)))


if __name__ == "__main__":
    main()

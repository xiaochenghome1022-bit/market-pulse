#!/usr/bin/env python3
"""24/7 read-only hourly market microstructure pulse collector (zero third-party deps).

Records ephemeral public microstructure data that free APIs do not preserve historically:
1. Hyperliquid Main Perps (BTC, ETH, SOL, HYPE, PAXG): mark/oracle gap, funding, OI, L2 spread & depth.
2. Hyperliquid HIP-3 'xyz' 24/7 Traditional Assets (GOLD, SILVER, CL, SP500, XYZ100, NVDA, etc.): same fields.
3. Polymarket Top 30 active events by 24h volume: live real-money probabilities & volume.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import pathlib
import urllib.request

HL_URL = "https://api.hyperliquid.xyz/info"
POLY_URL = "https://gamma-api.polymarket.com/events?active=true&closed=false&limit=35&order=volume24hr&ascending=false"
UA = {"User-Agent": "Mozilla/5.0 (compatible; MarketPulse/1.0)", "Accept": "application/json"}

MAIN_COINS = ["BTC", "ETH", "SOL", "HYPE", "PAXG"]
XYZ_COINS = [
    "xyz:GOLD", "xyz:SILVER", "xyz:CL", "xyz:BRENTOIL",
    "xyz:SP500", "xyz:XYZ100", "xyz:NVDA", "xyz:TSLA",
    "xyz:GOOGL", "xyz:AAPL", "xyz:MU", "xyz:SOXL",
    "xyz:SKHX", "xyz:SPCX", "xyz:ANT",
]


def _get_json(url: str, timeout: int = 15):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def _post_hl(payload: dict, timeout: int = 15):
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(HL_URL, data=data, headers={**UA, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def _book_metrics(coin: str) -> dict | None:
    try:
        bk = _post_hl({"type": "l2Book", "coin": coin}, timeout=12)
        lvls = bk.get("levels") or [[], []]
        bids, asks = lvls[0], lvls[1]
        if not bids or not asks:
            return None
        b0, a0 = float(bids[0]["px"]), float(asks[0]["px"])
        spr_bps = round((a0 - b0) / b0 * 10000, 2) if b0 > 0 else None
        bid5 = round(sum(float(x["px"]) * float(x["sz"]) for x in bids[:5]))
        ask5 = round(sum(float(x["px"]) * float(x["sz"]) for x in asks[:5]))
        bid10 = round(sum(float(x["px"]) * float(x["sz"]) for x in bids[:10]))
        ask10 = round(sum(float(x["px"]) * float(x["sz"]) for x in asks[:10]))
        return {
            "spr_bps": spr_bps,
            "bid5": bid5,
            "ask5": ask5,
            "bid10": bid10,
            "ask10": ask10,
        }
    except Exception:
        return None


def _pack_ctx(meta: dict, ctxs: list, targets: list[str], books: dict[str, dict | None]) -> dict:
    idx = {u["name"]: c for u, c in zip(meta.get("universe", []), ctxs)}
    out = {}
    for coin in targets:
        c = idx.get(coin)
        if not c:
            continue
        mark = float(c.get("markPx") or 0)
        orc = float(c.get("oraclePx") or 0)
        oi = float(c.get("openInterest") or 0) * mark
        vol = float(c.get("dayNtlVlm") or 0)
        fund_yr = float(c.get("funding") or 0) * 24 * 365 * 100
        prem_bps = float(c.get("premium") or 0) * 10000
        gap_bps = ((mark / orc) - 1) * 10000 if orc > 0 else 0.0
        row = {
            "mark": round(mark, 4),
            "orc": round(orc, 4),
            "gap_bps": round(gap_bps, 2),
            "prem_bps": round(prem_bps, 2),
            "fund_yr": round(fund_yr, 2),
            "oi_m": round(oi / 1e6, 2),
            "vol_m": round(vol / 1e6, 2),
        }
        bk = books.get(coin)
        if bk:
            row.update(bk)
        out[coin] = row
    return out


def fetch_polymarket() -> list[dict]:
    evs = _get_json(POLY_URL, timeout=15)
    out = []
    for ev in evs[:30]:
        mkts = []
        for m in (ev.get("markets") or []):
            try:
                prices = json.loads(m.get("outcomePrices") or "[]")
                yes_p = float(prices[0]) if prices else None
            except Exception:
                yes_p = None
            if yes_p is None:
                continue
            mkts.append({
                "q": (m.get("groupItemTitle") or m.get("question") or "")[:64],
                "p": round(yes_p, 4),
            })
        # Keep top 5 highest-probability outcomes for multi-outcome events to stay compact
        mkts.sort(key=lambda x: x["p"], reverse=True)
        out.append({
            "slug": ev.get("slug"),
            "title": (ev.get("title") or "")[:90],
            "v24_k": round(float(ev.get("volume24hr") or 0) / 1000, 1),
            "liq_k": round(float(ev.get("liquidity") or 0) / 1000, 1),
            "top": mkts[:5],
        })
    return out


def collect() -> dict:
    now = datetime.now(timezone.utc)
    all_coins = MAIN_COINS + XYZ_COINS
    with ThreadPoolExecutor(max_workers=12) as pool:
        f_main = pool.submit(_post_hl, {"type": "metaAndAssetCtxs"})
        f_xyz = pool.submit(_post_hl, {"type": "metaAndAssetCtxs", "dex": "xyz"})
        f_poly = pool.submit(fetch_polymarket)
        f_books = {c: pool.submit(_book_metrics, c) for c in all_coins}

        main_meta, main_ctxs = f_main.result()
        xyz_meta, xyz_ctxs = f_xyz.result()
        books = {c: fut.result() for c, fut in f_books.items()}
        try:
            poly = f_poly.result()
        except Exception as e:
            poly = [{"error": str(e)}]

    return {
        "ts_utc": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "hl_main": _pack_ctx(main_meta, main_ctxs, MAIN_COINS, books),
        "hl_xyz": _pack_ctx(xyz_meta, xyz_ctxs, XYZ_COINS, books),
        "polymarket_top": poly,
    }


def main(out_root: pathlib.Path | None = None) -> None:
    root = out_root or pathlib.Path(__file__).resolve().parent
    snap = collect()
    day = snap["ts_utc"][:10]
    month = day[:7]
    data_dir = root / "data" / month
    data_dir.mkdir(parents=True, exist_ok=True)

    line = json.dumps(snap, ensure_ascii=False, separators=(",", ":"))
    jsonl_path = data_dir / f"{day}.jsonl"
    with open(jsonl_path, "a", encoding="utf-8") as f:
        f.write(line + "\n")

    latest_path = root / "data" / "latest.json"
    with open(latest_path, "w", encoding="utf-8") as f:
        json.dump(snap, f, ensure_ascii=False, indent=2)

    print(
        f"OK {snap['ts_utc']} | hl_main={len(snap['hl_main'])} hl_xyz={len(snap['hl_xyz'])} "
        f"poly={len(snap['polymarket_top'])} | line_bytes={len(line.encode('utf-8'))}"
    )


if __name__ == "__main__":
    main()

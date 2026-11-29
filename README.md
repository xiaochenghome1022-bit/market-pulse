# market-pulse

24/7 hourly read-only microstructure logger built with zero third-party dependencies.

Records ephemeral public market state that free historical endpoints do not archive:

1. **Hyperliquid Main Perps (`BTC`, `ETH`, `SOL`, `HYPE`, `PAXG`)**: mark/oracle gap (`gap_bps`), funding rate (`fund_yr`), open interest (`oi_m`), 24h volume (`vol_m`), L2 spread (`spr_bps`), and Top-5 / Top-10 orderbook depth (`bid5`, `ask5`, `bid10`, `ask10` in USD).
2. **Hyperliquid HIP-3 `xyz` 24/7 Traditional Assets (`xyz:GOLD`, `xyz:SILVER`, `xyz:CL`, `xyz:BRENTOIL`, `xyz:SP500`, `xyz:XYZ100`, `xyz:NVDA`, `xyz:TSLA`, `xyz:GOOGL`, `xyz:AAPL`, `xyz:MU`, `xyz:SOXL`, `xyz:SKHX`, `xyz:SPCX`, `xyz:ANT`)**: identical microstructure snapshot across weekend & weekday sessions.
3. **Polymarket Top 30 Active Events**: live real-money probabilities (`top`) and 24h volume / liquidity.

## Data Layout
- `data/latest.json`: latest single snapshot (pretty-printed JSON).
- `data/YYYY-MM/YYYY-MM-DD.jsonl`: append-only UTC daily archive (1 compact JSON line per hour).

## Scope & Safety
- Public read-only APIs only. No private keys, no trading logic, no external credentials.

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any

from shared.adapters.groww_connector import GrowwConnector


@dataclass
class CandidateContract:
    strike: float
    option_type: str
    trading_symbol: str
    chain_volume: float
    chain_oi: float


def _to_float(value: Any, default: float = 0.0) -> float:
    try:
        if value is None:
            return default
        return float(value)
    except Exception:
        return default


def _extract_bid_ask_from_depth(depth: Any) -> tuple[float, float]:
    if not isinstance(depth, dict):
        return 0.0, 0.0

    best_bid = 0.0
    best_ask = 0.0

    buy = depth.get("buy")
    sell = depth.get("sell")

    if isinstance(buy, list) and buy:
        best_bid = _to_float((buy[0] or {}).get("price"), 0.0)
    if isinstance(sell, list) and sell:
        best_ask = _to_float((sell[0] or {}).get("price"), 0.0)

    return best_bid, best_ask


def _extract_candidates_from_strikes(strikes: Any) -> list[CandidateContract]:
    candidates: list[CandidateContract] = []

    if isinstance(strikes, dict):
        iterator = strikes.items()
    elif isinstance(strikes, list):
        iterator = []
        for row in strikes:
            if not isinstance(row, dict):
                continue
            strike = row.get("strike") or row.get("strike_price")
            iterator.append((strike, row))
    else:
        return candidates

    for strike_key, strike_payload in iterator:
        strike = _to_float(strike_key, 0.0)
        if strike <= 0 or not isinstance(strike_payload, dict):
            continue

        for side_key in ("CE", "PE", "ce", "pe"):
            side = strike_payload.get(side_key)
            if not isinstance(side, dict):
                continue

            trading_symbol = side.get("trading_symbol") or side.get("symbol")
            if not trading_symbol:
                continue

            option_type = "CE" if side_key.upper() == "CE" else "PE"
            candidates.append(
                CandidateContract(
                    strike=strike,
                    option_type=option_type,
                    trading_symbol=str(trading_symbol),
                    chain_volume=_to_float(side.get("volume"), 0.0),
                    chain_oi=_to_float(side.get("open_interest"), 0.0),
                )
            )

    return candidates


def _strike_window(candidates: list[CandidateContract], underlying_price: float, window: int) -> list[CandidateContract]:
    unique_strikes = sorted({c.strike for c in candidates})
    if not unique_strikes:
        return []

    if underlying_price <= 0:
        center = len(unique_strikes) // 2
    else:
        center = min(range(len(unique_strikes)), key=lambda i: abs(unique_strikes[i] - underlying_price))

    start = max(0, center - window)
    end = min(len(unique_strikes), center + window + 1)
    selected = set(unique_strikes[start:end])
    return [c for c in candidates if c.strike in selected]


async def run_contract_tradability_pass(
    provider: GrowwConnector,
    *,
    underlying: str,
    expiry: str,
    spread_threshold_pct: float = 0.30,
    strike_window: int = 5,
) -> dict[str, Any]:
    option_chain = await provider.fetch_option_chain(underlying, expiry)
    strikes = option_chain.get("strikes") if isinstance(option_chain, dict) else None
    candidates = _extract_candidates_from_strikes(strikes)

    if not candidates:
        return {
            "status": "INSUFFICIENT_DATA",
            "underlying": underlying,
            "expiry": expiry,
            "spread_threshold_pct": spread_threshold_pct,
            "shortlist": [],
            "rejects": [],
            "missing_fields": ["option_chain.strikes"],
        }

    underlying_price = _to_float(option_chain.get("underlying_ltp"), 0.0)
    if underlying_price <= 0:
        try:
            underlying_quote = await provider.fetch_quote(underlying)
            underlying_price = _to_float(underlying_quote.get("last_price"), 0.0)
        except Exception:
            underlying_price = 0.0

    selected_candidates = _strike_window(candidates, underlying_price, strike_window)

    shortlist: list[dict[str, Any]] = []
    rejects: list[dict[str, Any]] = []

    for contract in selected_candidates:
        try:
            quote = await provider.fetch_quote(contract.trading_symbol)
        except Exception as exc:
            rejects.append(
                {
                    "contract": {
                        "expiry": expiry,
                        "strike": contract.strike,
                        "type": contract.option_type,
                        "trading_symbol": contract.trading_symbol,
                    },
                    "why": [f"quote_error: {exc}"],
                }
            )
            continue

        bid = _to_float(quote.get("bid_price"), 0.0)
        ask = _to_float(quote.get("offer_price"), 0.0)
        if bid <= 0 or ask <= 0:
            depth_bid, depth_ask = _extract_bid_ask_from_depth(quote.get("depth"))
            bid = bid or depth_bid
            ask = ask or depth_ask

        volume = _to_float(quote.get("volume"), contract.chain_volume)
        oi = _to_float(quote.get("open_interest"), contract.chain_oi)

        reasons: list[str] = []
        if bid <= 0 or ask <= 0:
            reasons.append("missing_bid_or_ask")

        mid = (bid + ask) / 2 if bid > 0 and ask > 0 else 0.0
        spread = ask - bid if bid > 0 and ask > 0 else 0.0
        spread_pct = (spread / mid) * 100 if mid > 0 else 999.0

        if spread_pct > spread_threshold_pct:
            reasons.append(f"spread_pct {spread_pct:.2f} > {spread_threshold_pct:.2f}")
        if volume <= 0:
            reasons.append("volume<=0")
        if oi <= 0:
            reasons.append("open_interest<=0")

        payload = {
            "contract": {
                "expiry": expiry,
                "strike": contract.strike,
                "type": contract.option_type,
                "trading_symbol": contract.trading_symbol,
            },
            "metrics": {
                "bid": round(bid, 4),
                "ask": round(ask, 4),
                "mid": round(mid, 4),
                "spread": round(spread, 4),
                "spread_pct": round(spread_pct, 4),
                "volume": volume,
                "oi": oi,
            },
        }

        if reasons:
            rejects.append({**payload, "why": reasons})
            continue

        proximity_penalty = abs(contract.strike - underlying_price) / max(1.0, underlying_price)
        score = (2.0 - spread_pct) + min(volume, 200000) / 100000 + min(oi, 500000) / 250000 - proximity_penalty
        shortlist.append({**payload, "score": round(score, 6)})

    shortlist.sort(
        key=lambda x: (
            -x.get("score", 0.0),
            x["metrics"]["spread_pct"],
            -x["metrics"]["volume"],
            -x["metrics"]["oi"],
        )
    )

    final_shortlist = []
    for idx, item in enumerate(shortlist[:3], start=1):
        final_shortlist.append(
            {
                "rank": idx,
                "contract": item["contract"],
                "metrics": item["metrics"],
                "score": item["score"],
                "reasons": [
                    f"spread_pct={item['metrics']['spread_pct']:.2f} within threshold",
                    f"volume={item['metrics']['volume']}",
                    f"oi={item['metrics']['oi']}",
                ],
            }
        )

    status = "OK" if final_shortlist else "INSUFFICIENT_DATA"
    missing_fields = []
    if not final_shortlist:
        missing_fields.append("tradable_contracts_with_valid_spread_volume_oi")

    return {
        "status": status,
        "underlying": underlying,
        "underlying_price": round(underlying_price, 4),
        "expiry": expiry,
        "spread_threshold_pct": spread_threshold_pct,
        "shortlist": final_shortlist,
        "rejects": rejects,
        "missing_fields": missing_fields,
        "metadata": {
            "strike_candidates_total": len(candidates),
            "strike_window_used": strike_window,
            "contracts_evaluated": len(selected_candidates),
        },
    }

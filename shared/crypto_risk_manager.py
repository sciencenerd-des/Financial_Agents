from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import httpx


@dataclass(frozen=True)
class DrawdownAction:
    name: str
    reduce_size_pct: float = 1.0
    scalp_allowed: bool = True
    allow_new_entries: bool = True
    flatten_all: bool = False


class CryptoRiskManager:
    """
    Guardrails for automated crypto trading.

    Key controls implemented:
    - kill switch (env + file)
    - liquidity filter (24h quote volume)
    - spread/slippage filter
    - layer-aware risk sizing
    - correlation cap for same-direction exposure
    - dynamic daily drawdown throttles
    - weekly drawdown cooldown
    - max concurrent positions
    """

    MAJORS = {"BTCUSDT", "ETHUSDT"}
    DEFAULT_UNIVERSE = {
        "BTCUSDT", "ETHUSDT", "SOLUSDT", "XRPUSDT", "AVAXUSDT", "LINKUSDT",
        "DOGEUSDT", "ARBUSDT", "MATICUSDT", "ADAUSDT", "BNBUSDT", "DOTUSDT",
        "ATOMUSDT", "LTCUSDT", "OPUSDT", "NEARUSDT", "APTUSDT", "SUIUSDT"
    }

    def __init__(
        self,
        state_file: str = "data/crypto_risk_state.json",
        min_24h_volume_usd: float = 50_000_000,
        max_concurrent_positions: int = 8,
        correlation_cap_pct: float = 3.0,
        major_spread_limit_pct: float = 0.15,
        alt_spread_limit_pct: float = 0.30,
    ):
        self.state_path = Path(state_file)
        self.min_24h_volume_usd = float(min_24h_volume_usd)
        self.max_concurrent_positions = int(max_concurrent_positions)
        self.correlation_cap_pct = float(correlation_cap_pct)
        self.major_spread_limit_pct = float(major_spread_limit_pct)
        self.alt_spread_limit_pct = float(alt_spread_limit_pct)

    @staticmethod
    def is_crypto_symbol(symbol: str) -> bool:
        if not symbol:
            return False
        s = symbol.upper().strip()
        return s.endswith("USDT") or s in CryptoRiskManager.DEFAULT_UNIVERSE

    @staticmethod
    def normalize_symbol(symbol: str) -> str:
        return symbol.upper().strip()

    @staticmethod
    def infer_layer(trade_details: Dict[str, Any]) -> str:
        layer = (trade_details.get("layer") or trade_details.get("timeframe_layer") or "").strip().lower()
        if layer in {"scalp", "swing"}:
            return layer
        tf = str(trade_details.get("timeframe", "")).lower()
        if tf in {"5m", "15m"}:
            return "scalp"
        if tf in {"1h", "4h"}:
            return "swing"
        return "swing"

    @staticmethod
    def risk_pct(layer: str, is_alt: bool) -> float:
        # Midpoint of requested bands:
        # scalp: 0.25-0.5, swing: 0.75-1.25
        base = 0.375 if layer == "scalp" else 1.0
        if is_alt:
            base *= 0.5
        return base

    @staticmethod
    def side_of(trade_details: Dict[str, Any]) -> str:
        side = str(trade_details.get("side", "LONG")).upper()
        return "SHORT" if side == "SHORT" else "LONG"

    @staticmethod
    def _now_utc() -> datetime:
        return datetime.now(timezone.utc)

    def _load_state(self) -> Dict[str, Any]:
        if not self.state_path.exists():
            return {
                "cooldown_until": None,
                "updated_at": None,
            }
        try:
            return json.loads(self.state_path.read_text())
        except Exception:
            return {"cooldown_until": None, "updated_at": None}

    def _save_state(self, state: Dict[str, Any]) -> None:
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        state["updated_at"] = self._now_utc().isoformat()
        self.state_path.write_text(json.dumps(state, indent=2))

    def kill_switch_active(self) -> Tuple[bool, str]:
        if os.getenv("TRADING_KILL_SWITCH", "").strip().lower() in {"1", "true", "yes", "on"}:
            return True, "env:TRADING_KILL_SWITCH"

        kill_file = Path(os.getenv("TRADING_KILL_SWITCH_FILE", "data/kill_switch.json"))
        if kill_file.exists():
            try:
                data = json.loads(kill_file.read_text())
                if bool(data.get("active", False)):
                    return True, f"file:{kill_file}"
            except Exception:
                return True, f"file_parse_error:{kill_file}"
        return False, ""

    async def fetch_binance_ticker(self, symbol: str) -> Optional[Dict[str, float]]:
        s = self.normalize_symbol(symbol)
        url = "https://api.binance.com/api/v3/ticker/24hr"
        params = {"symbol": s}
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                resp = await client.get(url, params=params)
                if resp.status_code != 200:
                    return None
                j = resp.json()
                bid = float(j.get("bidPrice", 0.0) or 0.0)
                ask = float(j.get("askPrice", 0.0) or 0.0)
                last = float(j.get("lastPrice", 0.0) or 0.0)
                quote_volume = float(j.get("quoteVolume", 0.0) or 0.0)
                spread_pct = 0.0
                if bid > 0 and ask > 0:
                    mid = (bid + ask) / 2.0
                    spread_pct = ((ask - bid) / mid) * 100.0 if mid else 0.0
                return {
                    "last": last,
                    "bid": bid,
                    "ask": ask,
                    "quote_volume": quote_volume,
                    "spread_pct": spread_pct,
                }
        except Exception:
            return None

    def daily_loss_action(self, daily_pnl_pct: float) -> DrawdownAction:
        # Inputs expected as signed percentage points (e.g., -2.6)
        if daily_pnl_pct <= -5.0:
            return DrawdownAction("hard_stop", allow_new_entries=False, flatten_all=True, scalp_allowed=False)
        if daily_pnl_pct <= -4.0:
            return DrawdownAction("halt_new_entries", allow_new_entries=False, scalp_allowed=False)
        if daily_pnl_pct <= -2.5:
            return DrawdownAction("swing_only", reduce_size_pct=0.5, scalp_allowed=False, allow_new_entries=True)
        if daily_pnl_pct <= -1.5:
            return DrawdownAction("size_half", reduce_size_pct=0.5, scalp_allowed=True, allow_new_entries=True)
        return DrawdownAction("normal")

    def weekly_cooldown_check(self, weekly_pnl_pct: float) -> Tuple[bool, str]:
        state = self._load_state()
        now = self._now_utc()

        cooldown_until = state.get("cooldown_until")
        if cooldown_until:
            try:
                dt = datetime.fromisoformat(cooldown_until)
                if now < dt:
                    return True, f"weekly cooldown active until {dt.isoformat()}"
            except Exception:
                pass

        if weekly_pnl_pct <= -8.0:
            until = now + timedelta(hours=48)
            state["cooldown_until"] = until.isoformat()
            self._save_state(state)
            return True, f"weekly drawdown breach ({weekly_pnl_pct:.2f}%), cooldown until {until.isoformat()}"

        return False, ""

    def _same_direction_open_risk_pct(
        self,
        open_positions: List[Dict[str, Any]],
        side: str,
    ) -> float:
        total = 0.0
        for pos in open_positions:
            pos_side = str(pos.get("side", "LONG")).upper()
            if pos_side != side:
                continue
            total += float(pos.get("risk_pct", 0.0) or 0.0)
        return total

    async def validate_new_trade(
        self,
        trade_details: Dict[str, Any],
        open_positions: List[Dict[str, Any]],
        daily_pnl_pct: float,
        weekly_pnl_pct: float,
    ) -> Tuple[bool, str, DrawdownAction, Optional[Dict[str, float]]]:
        symbol = self.normalize_symbol(trade_details.get("symbol", ""))

        # Kill switch
        kill_on, reason = self.kill_switch_active()
        if kill_on:
            action = DrawdownAction("kill_switch", allow_new_entries=False, flatten_all=True, scalp_allowed=False)
            return False, f"kill switch active ({reason})", action, None

        # Weekly cooldown
        cooldown, cooldown_reason = self.weekly_cooldown_check(weekly_pnl_pct)
        if cooldown:
            action = DrawdownAction("cooldown", allow_new_entries=False, flatten_all=False, scalp_allowed=False)
            return False, cooldown_reason, action, None

        # Dynamic daily throttle
        action = self.daily_loss_action(daily_pnl_pct)
        if not action.allow_new_entries:
            return False, f"daily drawdown throttle: {action.name}", action, None

        layer = self.infer_layer(trade_details)
        if not action.scalp_allowed and layer == "scalp":
            return False, f"daily drawdown throttle: scalp paused ({action.name})", action, None

        # Universe check
        if symbol not in self.DEFAULT_UNIVERSE:
            return False, f"symbol not in approved universe: {symbol}", action, None

        # Max concurrent positions
        if len(open_positions) >= self.max_concurrent_positions:
            return False, f"max concurrent positions reached ({self.max_concurrent_positions})", action, None

        # Liquidity & spread
        ticker = await self.fetch_binance_ticker(symbol)
        if not ticker:
            return False, f"no ticker data for {symbol}", action, None

        if ticker["quote_volume"] < self.min_24h_volume_usd:
            return False, (
                f"liquidity below threshold for {symbol}: ${ticker['quote_volume']:,.0f} < ${self.min_24h_volume_usd:,.0f}"
            ), action, ticker

        spread_limit = self.major_spread_limit_pct if symbol in self.MAJORS else self.alt_spread_limit_pct
        if ticker["spread_pct"] > spread_limit:
            return False, (
                f"spread/slippage guard failed for {symbol}: {ticker['spread_pct']:.3f}% > {spread_limit:.3f}%"
            ), action, ticker

        # Correlation/directional cap (risk budget in % of capital)
        side = self.side_of(trade_details)
        is_alt = symbol not in self.MAJORS
        proposed_risk = self.risk_pct(layer=layer, is_alt=is_alt) * action.reduce_size_pct
        same_dir_open = self._same_direction_open_risk_pct(open_positions, side)
        if (same_dir_open + proposed_risk) > self.correlation_cap_pct:
            return False, (
                f"correlation cap breached: same-direction risk {same_dir_open + proposed_risk:.3f}% > "
                f"{self.correlation_cap_pct:.3f}%"
            ), action, ticker

        return True, "ok", action, ticker

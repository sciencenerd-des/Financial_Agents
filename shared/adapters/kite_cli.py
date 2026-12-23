"""Local, opt-in, read-only Kite market quote adapter.

This is deliberately not wired into the cloud-enabled perception/LLM pipeline.
The operator owns the official Kite executable and interactive login.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import selectors
import shutil
import signal
import subprocess
import threading
import time
from datetime import datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo

SOURCE = "zerodha_kite_cli"
MAX_INSTRUMENTS = 20
MAX_OUTPUT_BYTES = 256 * 1024
TIMEOUT_SECONDS = 15
FRESHNESS_SECONDS = 120
# Full quote endpoint is limited to one request/second. This limits starts in
# this Python process only; it cannot coordinate other CLI/market-data users.
_REQUEST_LOCK = threading.Lock()
_LAST_REQUEST_START: float | None = None
_IST = ZoneInfo("Asia/Kolkata")
_SYMBOL = re.compile(r"(?:NSE|BSE|NFO|BFO):[A-Z0-9][A-Z0-9 .&_-]{0,49}", re.ASCII)
_TIMESTAMP = re.compile(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})?")


class KiteUnavailable(Exception):
    """Carries only a controlled reason, never upstream diagnostics."""


def validate_instruments(instruments: list[str]) -> list[str]:
    if not 1 <= len(instruments) <= MAX_INSTRUMENTS:
        raise ValueError("provide 1–20 unique exchange-qualified instruments")
    result = []
    for item in instruments:
        if not isinstance(item, str) or not _SYMBOL.fullmatch(item) or item.endswith(" "):
            raise ValueError("invalid instrument; use e.g. NSE:NIFTY 50 or NSE:INFY")
        if item in result:
            raise ValueError("duplicate instrument")
        result.append(item)
    return result


def _terminate(proc: subprocess.Popen[bytes]) -> None:
    # A bounded one-shot child gets its own session; kill even if an inherited
    # pipe from a child process keeps the read open. No shell is involved.
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    try:
        proc.wait(timeout=1)
    except subprocess.TimeoutExpired:
        # Do not let a wedged subprocess turn the timeout into an unbounded wait.
        pass


def _run_quote(instruments: list[str]) -> tuple[int, bytes]:
    executable = shutil.which("kite")
    if executable is None:
        raise KiteUnavailable("KITE_NOT_INSTALLED")
    # The official local account session is handled by Kite, not by this
    # wrapper. Do not inherit KITE_* overrides, API tokens, or proxy variables.
    env = {key: os.environ[key] for key in ("HOME", "PATH", "LANG", "LC_ALL") if key in os.environ}
    deadline = time.monotonic() + TIMEOUT_SECONDS
    try:
        proc = subprocess.Popen(
            [os.path.abspath(executable), "--json", "market", "quote", *instruments],
            shell=False, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, env=env, start_new_session=True,
        )
    except OSError:
        raise KiteUnavailable("KITE_PROCESS_FAILED") from None
    assert proc.stdout is not None
    content = bytearray()
    finished = False
    try:
        with selectors.DefaultSelector() as selector:
            selector.register(proc.stdout, selectors.EVENT_READ)
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0 or not selector.select(remaining):
                    raise KiteUnavailable("KITE_TIMEOUT")
                chunk = os.read(proc.stdout.fileno(), 8192)
                if not chunk:
                    break
                content.extend(chunk)
                if len(content) > MAX_OUTPUT_BYTES:
                    raise KiteUnavailable("KITE_RESPONSE_TOO_LARGE")
        try:
            code = proc.wait(timeout=max(0, deadline - time.monotonic()))
        except subprocess.TimeoutExpired:
            raise KiteUnavailable("KITE_TIMEOUT") from None
        finished = True
        return code, bytes(content)
    except OSError:
        raise KiteUnavailable("KITE_PROCESS_FAILED") from None
    finally:
        proc.stdout.close()
        if not finished:
            _terminate(proc)


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def _invalid_constant(_value: str) -> Any:
    raise ValueError("non-finite JSON constant")


def _decode_payload(code: int, data: bytes) -> dict[str, Any]:
    try:
        value = json.loads(data.decode("utf-8"), object_pairs_hook=_unique_object, parse_constant=_invalid_constant)
    except (UnicodeError, ValueError, RecursionError):
        raise KiteUnavailable("KITE_INVALID_RESPONSE" if code == 0 else "KITE_REQUEST_FAILED") from None
    if code != 0 or isinstance(value, dict) and value.get("ok") is False:
        # Inspect known error types/text only to classify the failure; never
        # return or persist the untrusted upstream text, paths or credentials.
        error = value.get("error") if isinstance(value, dict) else None
        error_type = error.get("type") if isinstance(error, dict) else None
        message = error.get("message") if isinstance(error, dict) else None
        if error_type in ("MissingSession", "TokenException") or isinstance(message, str) and (
            "session expired" in message.lower() or "not logged in" in message.lower()
        ):
            raise KiteUnavailable("KITE_LOGIN_REQUIRED")
        if isinstance(message, str) and re.search(r"\bHTTP\s+429\b", message, re.IGNORECASE):
            raise KiteUnavailable("KITE_RATE_LIMITED")
        raise KiteUnavailable("KITE_REQUEST_FAILED")
    if not isinstance(value, dict):
        raise KiteUnavailable("KITE_INVALID_RESPONSE")
    return value


def _number(value: Any, *, integer: bool = False) -> int | float | None:
    if value is None:
        return None
    if type(value) not in (int, float) or integer and type(value) is not int:
        raise ValueError("invalid numeric field")
    if not 0 <= value <= 2**63 - 1 or not math.isfinite(value):
        raise ValueError("invalid numeric field")
    return value


def _timestamp(value: Any, retrieved_at: datetime) -> tuple[str | None, float | None, str]:
    if value is None:
        return None, None, "unknown"
    if not isinstance(value, str) or not _TIMESTAMP.fullmatch(value):
        raise ValueError("invalid timestamp")
    parsed = datetime.fromisoformat(value)
    # Official examples omit timezone for Indian exchange quotes.
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=_IST)
    parsed = parsed.astimezone(timezone.utc)
    age = (retrieved_at - parsed).total_seconds()
    quality = "future" if age < 0 else "fresh" if age <= FRESHNESS_SECONDS else "stale"
    return parsed.isoformat(), round(age, 3), quality


def _best_price(depth: dict[str, Any], side: str) -> int | float | None:
    entries = depth.get(side)
    if entries is None:
        return None
    if not isinstance(entries, list) or len(entries) > 5:
        raise ValueError("invalid depth")
    valid = []
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError("invalid depth")
        price = _number(entry.get("price"))
        qty = _number(entry.get("quantity"), integer=True)
        if price is not None and qty is not None and price > 0 and qty > 0:
            valid.append(price)
    if not valid:
        return None
    return max(valid) if side == "buy" else min(valid)


def _normalize(instrument: str, data: Any, retrieved_at: datetime) -> dict[str, Any]:
    def unavailable(reason: str) -> dict[str, Any]:
        return {"instrument": instrument, "status": "UNAVAILABLE", "reason": reason, "quote": None}

    if data is None:
        return unavailable("instrument_missing")
    if not isinstance(data, dict):
        return unavailable("invalid_quote")
    try:
        token = _number(data.get("instrument_token"), integer=True)
        if token is not None and not 0 < token <= 2**32 - 1:
            raise ValueError("invalid token")
        observed, age, quality = _timestamp(data.get("timestamp"), retrieved_at)
        trade_time, trade_age, trade_quality = _timestamp(data.get("last_trade_time"), retrieved_at)
        last = _number(data.get("last_price"))
        volume = _number(data.get("volume"), integer=True)
        # OI applies to listed derivatives, not ordinary equities or indices.
        raw_oi = _number(data.get("oi"))
        oi = raw_oi if instrument.startswith(("NFO:", "BFO:")) else None
        ohlc = data.get("ohlc")
        if ohlc is None:
            ohlc = {}
        if not isinstance(ohlc, dict):
            raise ValueError("invalid OHLC")
        candle = {key: _number(ohlc.get(key)) for key in ("open", "high", "low", "close")}
        previous_close = candle["close"]
        change_pct = (last - previous_close) * 100 / previous_close if last and previous_close else None
        if change_pct is not None and not math.isfinite(change_pct):
            change_pct = None
        depth = data.get("depth")
        if depth is None:
            depth = {}
        if not isinstance(depth, dict):
            raise ValueError("invalid depth")
        bid, ask = _best_price(depth, "buy"), _best_price(depth, "sell")
        book = "unknown" if bid is None or ask is None else "crossed" if bid > ask else "observed"
        spread = ask - bid if book == "observed" else None
        spread_pct = spread / ((bid + ask) / 2) * 100 if spread is not None else None
        if spread_pct is not None and not math.isfinite(spread_pct):
            spread_pct = None
        quote = {
            "instrument_token": token,
            "exchange_timestamp_utc": observed,
            "quote_age_seconds": age,
            "quote_freshness": quality,
            "last_trade_time_utc": trade_time,
            "last_trade_age_seconds": trade_age,
            "last_trade_freshness": trade_quality,
            "last_price": last,
            "open": candle["open"], "high": candle["high"], "low": candle["low"],
            "previous_close": previous_close,
            "change_pct": change_pct,
            "volume": volume, "open_interest": oi,
            "best_bid": bid, "best_ask": ask,
            "book_status": book, "spread": spread, "spread_pct": spread_pct,
        }
    except (ValueError, OverflowError):
        return unavailable("invalid_quote")
    reasons = []
    if token is None or not last:
        reasons.append("missing_token_or_positive_price")
    if quality != "fresh":
        reasons.append("quote_timestamp_" + quality)
    if trade_quality == "future":
        reasons.append("trade_timestamp_future")
    if book == "crossed":
        reasons.append("crossed_book")
    if instrument.startswith(("NFO:", "BFO:")):
        if oi is None or volume is None:
            reasons.append("missing_derivative_volume_or_oi")
        if book != "observed":
            reasons.append("missing_valid_two_sided_depth")
    # A fresh exchange quote is not a tradeability claim. Per-field nulls,
    # trade freshness, book status and market-state unknown remain explicit.
    return {"instrument": instrument, "status": "PARTIAL" if reasons else "OBSERVED",
            "reasons": reasons, "quote": quote}


def snapshot(instruments: list[str]) -> dict[str, Any]:
    """Return one finite quote batch, not a feed, strategy, or trade order."""
    global _LAST_REQUEST_START
    instruments = validate_instruments(instruments)
    try:
        if not _REQUEST_LOCK.acquire(blocking=False):
            raise KiteUnavailable("KITE_RATE_LIMITED")
        try:
            now = time.monotonic()
            if _LAST_REQUEST_START is not None and now - _LAST_REQUEST_START < 1:
                raise KiteUnavailable("KITE_RATE_LIMITED")
            _LAST_REQUEST_START = now
            code, output = _run_quote(instruments)
            data = _decode_payload(code, output)
            if not data.keys() <= set(instruments):
                raise KiteUnavailable("KITE_INVALID_RESPONSE")
        finally:
            _REQUEST_LOCK.release()
    except KiteUnavailable as exc:
        return {"source": SOURCE, "status": "UNAVAILABLE", "reason": str(exc),
                "market_state": "unknown", "retrieved_at_utc": None, "instruments": []}
    retrieved_at = datetime.now(timezone.utc)
    rows = [_normalize(instrument, data.get(instrument), retrieved_at) for instrument in instruments]
    status = "OBSERVED" if all(row["status"] == "OBSERVED" for row in rows) else (
        "UNAVAILABLE" if all(row["status"] == "UNAVAILABLE" for row in rows) else "PARTIAL"
    )
    return {
        "source": SOURCE, "status": status, "market_state": "unknown",
        "retrieved_at_utc": retrieved_at.isoformat(),
        "quote_freshness_threshold_seconds": FRESHNESS_SECONDS,
        "instruments": rows,
    }


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        # User input is not needed in failure diagnostics.
        self.exit(2, "Invalid arguments. Use exchange-qualified instruments; see --help.\n")


def main(argv: list[str] | None = None) -> int:
    parser = _Parser(description="Local read-only Kite quote snapshot; private operator use only.",
                     allow_abbrev=False)
    parser.add_argument("instruments", nargs="+", metavar="EXCHANGE:SYMBOL")
    args = parser.parse_args(argv)
    try:
        result = snapshot(args.instruments)
    except ValueError:
        parser.error("invalid instruments")
    print(json.dumps(result, ensure_ascii=True, allow_nan=False))
    return {"OBSERVED": 0, "PARTIAL": 3, "UNAVAILABLE": 1}[result["status"]]


if __name__ == "__main__":
    raise SystemExit(main())

"""Offline tests: the only executable used is a synthetic fake Kite."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from shared.adapters import kite_cli as kite


def quote(now: datetime, *, derivative: bool = False) -> dict:
    return {
        "instrument_token": 12345,
        "timestamp": now.astimezone(kite._IST).isoformat(sep=" ", timespec="seconds").split("+")[0],
        "last_trade_time": now.astimezone(kite._IST).isoformat(sep=" ", timespec="seconds").split("+")[0],
        "last_price": 125,
        "volume": 1234,
        "oi": 4321 if derivative else 0,
        "ohlc": {"open": 120, "high": 130, "low": 119, "close": 100},
        "depth": {
            "buy": [{"price": 0, "quantity": 0}, {"price": 124, "quantity": 9}, {"price": 123, "quantity": 4}],
            "sell": [{"price": 127, "quantity": 4}, {"price": 126, "quantity": 1}],
        },
        "private_provider_field": "synthetic-not-for-output",
    }


class QuoteContractTest(unittest.TestCase):
    def setUp(self):
        self.now = datetime.now(timezone.utc)
        self.rate = patch.object(kite, "_LAST_REQUEST_START", None)
        self.rate.start()
        self.addCleanup(self.rate.stop)

    def invoke(self, instruments, payload, code=0):
        with patch.object(kite, "_run_quote", return_value=(code, json.dumps(payload).encode())) as run:
            result = kite.snapshot(instruments)
            run.assert_called_once_with(instruments)
        return result

    def test_one_batched_request_and_observed_values(self):
        symbols = ["NSE:NIFTY 50", "NFO:TEST26DEC100CE"]
        output = self.invoke(symbols, {symbols[0]: quote(self.now), symbols[1]: quote(self.now, derivative=True)})
        self.assertEqual(output["status"], "OBSERVED")
        self.assertEqual(output["market_state"], "unknown")
        self.assertEqual([r["instrument"] for r in output["instruments"]], symbols)
        cash, contract = [r["quote"] for r in output["instruments"]]
        self.assertEqual(cash["change_pct"], 25.0)
        self.assertIsNone(cash["open_interest"])
        self.assertEqual(contract["open_interest"], 4321)
        self.assertEqual(contract["volume"], 1234)
        self.assertEqual(contract["best_bid"], 124)
        self.assertEqual(contract["best_ask"], 126)
        self.assertEqual(contract["spread_pct"], 1.6)
        self.assertEqual(cash["quote_freshness"], "fresh")
        self.assertEqual(datetime.fromisoformat(cash["exchange_timestamp_utc"]), self.now.replace(microsecond=0))
        self.assertNotIn("synthetic-not-for-output", json.dumps(output))

    def test_missing_symbol_and_closed_or_stale_not_substituted(self):
        result = self.invoke(["NSE:NIFTY 50", "BSE:SENSEX"],
                             {"NSE:NIFTY 50": quote(self.now - timedelta(days=1))})
        self.assertEqual(result["status"], "PARTIAL")
        a, b = result["instruments"]
        self.assertEqual(a["quote"]["quote_freshness"], "stale")
        self.assertGreater(a["quote"]["quote_age_seconds"], 120)
        self.assertEqual(b, {"instrument": "BSE:SENSEX", "status": "UNAVAILABLE",
                             "reason": "instrument_missing", "quote": None})
        self.assertEqual(result["market_state"], "unknown")

    def test_missing_timestamp_and_fields_unknown(self):
        payload = {"NSE:TEST": {"last_price": 125, "instrument_token": 7}}
        output = self.invoke(["NSE:TEST"], payload)
        row = output["instruments"][0]
        self.assertEqual(row["status"], "PARTIAL")
        for name in ("exchange_timestamp_utc", "quote_age_seconds", "volume",
                     "open_interest", "previous_close", "change_pct", "spread"):
            self.assertIsNone(row["quote"][name])
        self.assertEqual(row["quote"]["quote_freshness"], "unknown")

    def test_future_timestamp_no_freshness_claim(self):
        result = self.invoke(["NSE:TEST"], {"NSE:TEST": quote(self.now + timedelta(minutes=5))})
        self.assertEqual(result["status"], "PARTIAL")
        self.assertEqual(result["instruments"][0]["quote"]["quote_freshness"], "future")

    def test_strict_numeric_fields(self):
        for key, value in [("last_price", True), ("last_price", "100"), ("volume", 1.2),
                           ("last_price", -1), ("instrument_token", 2**32), ("oi", 2**100)]:
            with self.subTest(key=key, value=value):
                data = quote(self.now)
                data[key] = value
                row = kite._normalize("NSE:TEST", data, self.now)
                self.assertEqual(row["reason"], "invalid_quote")
                self.assertIsNone(row["quote"])

    def test_crossed_book_exposed_but_no_spread(self):
        data = quote(self.now, derivative=True)
        data["depth"]["buy"][1]["price"] = 130
        row = kite._normalize("NFO:TEST26DEC100PE", data, self.now)
        self.assertEqual(row["status"], "PARTIAL")
        self.assertEqual(row["quote"]["book_status"], "crossed")
        self.assertIsNone(row["quote"]["spread_pct"])

    def test_missing_derivative_data_partial(self):
        data = quote(self.now, derivative=True)
        del data["oi"]
        data["depth"]["sell"] = []
        row = kite._normalize("NFO:TEST26DEC100PE", data, self.now)
        self.assertEqual(row["status"], "PARTIAL")
        self.assertIsNone(row["quote"]["open_interest"])
        self.assertIsNone(row["quote"]["best_ask"])
        self.assertIn("missing_derivative_volume_or_oi", row["reasons"])

    def test_auth_error_sanitized(self):
        result = self.invoke(["NSE:TEST"], {"ok": False, "error": {"type": "MissingSession",
                                     "message": "synthetic-private-secret"}}, code=1)
        self.assertEqual(result["reason"], "KITE_LOGIN_REQUIRED")
        self.assertNotIn("synthetic-private-secret", json.dumps(result))

    def test_rate_limited_provider_error_no_retry(self):
        result = self.invoke(["NSE:TEST"], {"ok": False, "error": {"type": "Error",
                                     "message": "HTTP 429 synthetic-private-secret"}}, code=1)
        self.assertEqual(result["reason"], "KITE_RATE_LIMITED")
        self.assertNotIn("synthetic-private-secret", json.dumps(result))

    def test_rate_limited_local_process(self):
        kite._LAST_REQUEST_START = time.monotonic()
        with patch.object(kite, "_run_quote") as run:
            result = kite.snapshot(["NSE:TEST"])
            self.assertEqual(result["reason"], "KITE_RATE_LIMITED")
            run.assert_not_called()

    def test_reject_nonfinite_duplicate_json_and_unexpected_response(self):
        for bad in (b'{"NSE:TEST": {"last_price": NaN}}', b'{"x": 1, "x": 2}',
                    b'null', b'\xff', b'{'):
            with self.subTest(bad=bad):
                with self.assertRaisesRegex(kite.KiteUnavailable, "KITE_INVALID_RESPONSE"):
                    kite._decode_payload(0, bad)
        self.assertEqual(self.invoke(["NSE:TEST"], {"unexpected": {}})["reason"], "KITE_INVALID_RESPONSE")

    def test_reject_arg_injection_and_unbounded_batch_before_run(self):
        for bad in (["--confirm"], ["NSE:TEST;whoami"], ["NSE:TEST\n"], ["NSE:--confirm"],
                    ["NSE:TEST", "NSE:TEST"], ["NSE:X"] * 21, ["MCX:TEST"], []):
            with self.subTest(bad=bad), patch.object(kite, "_run_quote") as run:
                with self.assertRaises(ValueError):
                    kite.snapshot(bad)
                run.assert_not_called()


@unittest.skipUnless(os.name == "posix", "local POSIX process adapter")
class ProcessBoundaryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.fake = Path(self.tmp.name) / "kite"
        self.env = {
            **os.environ, "PATH": self.tmp.name + os.pathsep + os.environ.get("PATH", ""),
            "KITE_ACCESS_TOKEN": "synthetic-token-must-not-pass",
            "KITE_API_ROOT": "synthetic-override-must-not-pass",
            "GROWW_ACCESS_TOKEN": "synthetic-token-must-not-pass",
        }
        self.rate = patch.object(kite, "_LAST_REQUEST_START", None)
        self.rate.start()
        self.addCleanup(self.rate.stop)

    def fixture(self, body):
        self.fake.write_text(f"#!{sys.executable}\n" + body)
        self.fake.chmod(0o700)

    def test_actual_operator_entry_point_fixed_argv_and_no_secrets(self):
        payload = {"NSE:NIFTY 50": quote(datetime.now(timezone.utc))}
        self.fixture(
            "import sys, os\n"
            "assert sys.argv[1:] == ['--json', 'market', 'quote', 'NSE:NIFTY 50']\n"
            "assert not any(key.startswith(('KITE_', 'GROWW_')) for key in os.environ)\n"
            "assert sys.stdin.read() == ''\n"
            "print('synthetic private stderr', file=sys.stderr)\n"
            f"print({json.dumps(json.dumps(payload))})\n"
        )
        run = subprocess.run(
            [sys.executable, "-m", "shared.adapters.kite_cli", "NSE:NIFTY 50"],
            env=self.env, capture_output=True, text=True, timeout=20,
        )
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(json.loads(run.stdout)["status"], "OBSERVED")
        self.assertNotIn("synthetic private stderr", run.stderr + run.stdout)
        self.assertNotIn("synthetic-token-must-not-pass", run.stdout + run.stderr)

    def test_actual_entry_point_rejects_order_flags_before_subprocess(self):
        self.fixture("raise RuntimeError('must never execute')\n")
        run = subprocess.run(
            [sys.executable, "-m", "shared.adapters.kite_cli", "NSE:TEST", "--confirm"],
            env=self.env, capture_output=True, text=True, timeout=20,
        )
        self.assertEqual(run.returncode, 2)
        self.assertEqual(run.stdout, "")
        self.assertNotIn("must never execute", run.stderr)

    def test_actual_entry_point_returns_explicit_partial_and_unavailable(self):
        payload = {"NSE:TEST": quote(datetime.now(timezone.utc) - timedelta(days=1))}
        self.fixture(f"print({json.dumps(json.dumps(payload))})\n")
        args = [sys.executable, "-m", "shared.adapters.kite_cli", "NSE:TEST"]
        run = subprocess.run(args, env=self.env, capture_output=True, text=True, timeout=20)
        self.assertEqual(run.returncode, 3)
        row = json.loads(run.stdout)["instruments"][0]
        self.assertEqual(row["quote"]["quote_freshness"], "stale")
        self.fixture("print('{\"ok\":false,\"error\":{\"type\":\"MissingSession\"}}')\nraise SystemExit(1)\n")
        run = subprocess.run(args, env=self.env, capture_output=True, text=True, timeout=20)
        self.assertEqual(run.returncode, 1)
        self.assertEqual(json.loads(run.stdout)["reason"], "KITE_LOGIN_REQUIRED")

    def test_output_bound_and_deadline(self):
        self.fixture("print('x' * 300000)\n")
        with patch.dict(os.environ, self.env, clear=True):
            with self.assertRaisesRegex(kite.KiteUnavailable, "KITE_RESPONSE_TOO_LARGE"):
                kite._run_quote(["NSE:TEST"])
        self.fixture("import time\ntime.sleep(10)\n")
        with patch.dict(os.environ, self.env, clear=True), patch.object(kite, "TIMEOUT_SECONDS", 0.15):
            start = time.monotonic()
            with self.assertRaisesRegex(kite.KiteUnavailable, "KITE_TIMEOUT"):
                kite._run_quote(["NSE:TEST"])
            self.assertLess(time.monotonic() - start, 2)

    def test_absent_binary_no_install_or_fallback(self):
        with patch.object(kite.shutil, "which", return_value=None), patch.object(kite.subprocess, "Popen") as proc:
            result = kite.snapshot(["NSE:TEST"])
            self.assertEqual(result["reason"], "KITE_NOT_INSTALLED")
            proc.assert_not_called()


if __name__ == "__main__":
    unittest.main()

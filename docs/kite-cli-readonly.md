# Local Zerodha Kite quote adapter (read-only)

Financial_Agents' new optional provider retrieves one private market-quote
snapshot via the official Zerodha Kite CLI. It exists alongside the Groww
adapter, not as an automatic replacement. The current perception workflow may
estimate missing features and send market context to configured cloud models
and memory services; the Kite path is therefore deliberately separate and
does **not** call the gateway, LLM, memory store, strategy, approval or
execution services. No new dependency or live account is required for tests.

## First local use

1. On your own Mac or Linux machine, install the **official**
   [Kite CLI](https://github.com/zerodha/kite-cli) according to its installation
   guide. Ensure the trusted installed executable is on your PATH.
2. Log in yourself in a local interactive terminal using `kite auth login`.
   The adapter never invokes login, asks for credentials, reads Kite
   configuration, or passes credential environment overrides. Use the normal
   official CLI session for your own account; avoid custom API endpoints or
   running this on a shared/remote server. Access tokens expire daily.
3. From the Financial_Agents repository, in its normal Python environment:

       python -m shared.adapters.kite_cli "NSE:NIFTY 50" "NSE:NIFTY BANK"

   Explicitly identified equity and listed derivative contracts also work when
   the instrument exists; identify expiry/contract symbols yourself. Do not
   guess derivative symbols. The adapter does not fetch a full option chain.

The only possible broker command is `kite --json market quote` plus 1–20
unique, validated `EXCHANGE:SYMBOL` arguments (NSE/BSE/NFO/BFO only). This
is a one-shot quote request, not a streaming or trading tool. No orders,
price alerts, GTT, raw requests, login, config, shell interpreter or
`--confirm` flags are exposed. The CLI uses its official locally saved
session; the wrapper does not forward `KITE_*` overrides. Its own credential
storage and authentication remain Kite's responsibility.

There is no automatic retry, and calls in the same process are limited to
one start per second. Iterate no faster than the broker's documented rate
limit, including other Kite applications/processes; the wrapper cannot
coordinate across them and does not schedule polling. Each child is bounded
to 15 seconds and 256 KiB stdout; upstream stderr and raw errors are discarded.

## Data quality and return contract

The JSON response names its source, requested instruments, and actual UTC
retrieval time; if a provider request failed, retrieval time is null.
Each instrument is matched by the exact requested exchange-symbol key.
The quote packet timestamp is parsed as IST when no offset is supplied (the
documented examples are Indian exchange timestamps), and displayed in UTC
along with age, and separate last-trade time and age when available.

- `OBSERVED` (exit 0): all requested rows contain positive prices,
  valid identifiers and quote timestamps no more than 120 seconds old.
  Derivative quotes additionally require reported volume/OI and a valid
  two-sided book to avoid a misleading fully observed result. This is
  snapshot evidence, **not** confirmation of an open market or tradability.
- `PARTIAL` (exit 3): at least one row is unavailable or has a quality
  concern (stale/unknown/future timestamp, missing price/token,
  missing derivative fields, or crossed depth). Review each row.
- `UNAVAILABLE` (exit 1): no requested row is available, or the command
  failed. Only controlled error categories are returned. If
  `KITE_LOGIN_REQUIRED`, authenticate yourself; no agent login is attempted.
- Invalid user inputs exit 2 before executing the CLI.

Price, OHLC/previous close, volume, observed derivative OI and best usable
bid/ask are normalized from documented quote fields. Change percentage is
derived from observed last price and previous close, spread percentage from
observed uncrossed bid/ask and midpoint. Unsupported, missing and unavailable
values are null, never silently replaced by Groww, yfinance or synthetic data.
Ordinary equity/index OI is null. No fabricated IV, Greeks, option-chain PCR,
historical candles, holdings, positions, trade recommendations or account
information are produced. Market state is always `unknown`, rather than
inferring market-open status from packet age. Fresh packets can still describe
old last trades; separate last-trade freshness communicates that distinction.

## Privacy, source terms and tests

Use this only for your own local analysis. Do not expose or replicate real
exchange prices or account data in dashboards, public apps, artifacts, source
control, or cloud model prompts. The adapter writes nothing to disk and has
no server or remote endpoint; avoid redirecting its output to tracked files.
Data redistribution to other applications/platforms needs appropriate rights.

The regression suite uses a synthetic executable (never an active account),
invalid/missing/stale/future quote fixtures and a mock process seam. Run:

    python -m unittest discover -s tests -p test_kite_cli.py -v

**Sources:** [Kite CLI agent integration](https://github.com/zerodha/kite-cli/blob/main/docs/guide/agents.md),
[quote commands](https://github.com/zerodha/kite-cli/blob/main/docs/guide/market-data.md),
[raw JSON contract](https://github.com/zerodha/kite-cli/blob/main/docs/guide/scripting.md),
[full quote response fields](https://kite.trade/docs/connect/v3/market-quotes/),
[rate limits](https://github.com/zerodha/kite-cli/blob/main/docs/guide/troubleshooting.md#rate-limits),
[market-data redistribution restriction](https://support.zerodha.com/category/trading-and-markets/general-kite/kite-api/articles/can-i-use-historical-and-live-data-taken-from-kite-connect-api-on-other-platforms).

"""
Independent Option Pricer.

Pure-Python Black-Scholes and Binomial option pricing with full Greeks,
independent of any external pricing library.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal

import numpy as np
from scipy.stats import norm


# ---------------------------------------------------------------------------
# Data class
# ---------------------------------------------------------------------------

@dataclass
class PricingResult:
    """Full pricing output for a single vanilla option."""
    price: float
    delta: float
    gamma: float
    vega: float
    theta: float
    option_type: str  # "call" or "put"


@dataclass
class SpreadPricing:
    """Pricing summary for a multi-leg spread."""
    net_premium: float
    max_loss: float
    max_profit: float
    breakevens: list[float]


# ---------------------------------------------------------------------------
# Black-Scholes
# ---------------------------------------------------------------------------

class OptionPricer:
    """Independent option pricer using Black-Scholes and Binomial models."""

    @staticmethod
    def black_scholes(
        S: float,
        K: float,
        T: float,
        r: float,
        sigma: float,
        option_type: Literal["call", "put"] = "call",
    ) -> PricingResult:
        """
        Black-Scholes-Merton pricing with analytical Greeks.

        Parameters
        ----------
        S     : Spot price
        K     : Strike price
        T     : Time to expiry (years)
        r     : Risk-free rate (annualized)
        sigma : Implied volatility (annualized)
        option_type : "call" or "put"
        """
        if T <= 0 or sigma <= 0 or S <= 0 or K <= 0:
            intrinsic = max(S - K, 0) if option_type == "call" else max(K - S, 0)
            delta = 1.0 if (option_type == "call" and S > K) else (-1.0 if (option_type == "put" and K > S) else 0.0)
            return PricingResult(price=intrinsic, delta=delta, gamma=0, vega=0, theta=0, option_type=option_type)

        sqrt_T = math.sqrt(T)
        d1 = (math.log(S / K) + (r + 0.5 * sigma**2) * T) / (sigma * sqrt_T)
        d2 = d1 - sigma * sqrt_T

        nd1 = norm.cdf(d1)
        nd2 = norm.cdf(d2)
        npdf_d1 = norm.pdf(d1)

        discount = math.exp(-r * T)

        if option_type == "call":
            price = S * nd1 - K * discount * nd2
            delta = nd1
            theta = (-(S * npdf_d1 * sigma) / (2 * sqrt_T)
                     - r * K * discount * nd2) / 365
        else:
            price = K * discount * norm.cdf(-d2) - S * norm.cdf(-d1)
            delta = nd1 - 1.0
            theta = (-(S * npdf_d1 * sigma) / (2 * sqrt_T)
                     + r * K * discount * norm.cdf(-d2)) / 365

        gamma = npdf_d1 / (S * sigma * sqrt_T)
        vega = S * npdf_d1 * sqrt_T / 100  # per 1% vol move

        return PricingResult(
            price=round(price, 4),
            delta=round(delta, 4),
            gamma=round(gamma, 6),
            vega=round(vega, 4),
            theta=round(theta, 4),
            option_type=option_type,
        )

    # ---- Binomial (CRR) ---------------------------------------------------

    @staticmethod
    def binomial(
        S: float,
        K: float,
        T: float,
        r: float,
        sigma: float,
        option_type: Literal["call", "put"] = "call",
        steps: int = 200,
    ) -> float:
        """
        Cox-Ross-Rubinstein binomial tree pricing.
        Returns the option price only (Greeks from BS are preferred).
        """
        if T <= 0 or sigma <= 0 or S <= 0 or K <= 0:
            return max(S - K, 0) if option_type == "call" else max(K - S, 0)

        dt = T / steps
        u = math.exp(sigma * math.sqrt(dt))
        d = 1.0 / u
        p = (math.exp(r * dt) - d) / (u - d)
        disc = math.exp(-r * dt)

        # Terminal payoffs
        prices = np.array([S * u**(steps - i) * d**i for i in range(steps + 1)])
        if option_type == "call":
            payoffs = np.maximum(prices - K, 0)
        else:
            payoffs = np.maximum(K - prices, 0)

        # Backward induction
        for _ in range(steps):
            payoffs = disc * (p * payoffs[:-1] + (1 - p) * payoffs[1:])

        return round(float(payoffs[0]), 4)

    # ---- Spread pricing ----------------------------------------------------

    @classmethod
    def price_spread(
        cls,
        legs: list[dict],
        spot: float,
        tte: float,
        r: float = 0.07,
        default_iv: float = 0.20,
    ) -> SpreadPricing:
        """
        Price a multi-leg spread.

        Each leg dict: {action, instrument, strike, quantity, iv (optional)}
        """
        net_premium = 0.0
        leg_prices = []

        for leg in legs:
            strike = leg.get("strike", spot)
            iv = leg.get("iv", default_iv)
            opt_type = "call" if leg.get("instrument") == "call" else "put"
            qty = leg.get("quantity", 1)
            action = leg.get("action", "buy")

            result = cls.black_scholes(spot, strike, tte, r, iv, opt_type)
            signed_price = result.price * qty if action == "buy" else -result.price * qty
            net_premium += signed_price
            leg_prices.append({"leg": leg, "price": result.price, "signed": signed_price})

        # Estimate max loss/profit by sweeping expiry prices
        strikes = [l.get("strike", spot) for l in legs]
        test_range = np.linspace(min(strikes) * 0.85, max(strikes) * 1.15, 200)
        pnls = []
        for s_exp in test_range:
            pnl = -net_premium  # initial cost
            for leg in legs:
                strike = leg.get("strike", spot)
                opt_type = leg.get("instrument", "call")
                qty = leg.get("quantity", 1)
                action = leg.get("action", "buy")

                if opt_type == "call":
                    intrinsic = max(s_exp - strike, 0)
                else:
                    intrinsic = max(strike - s_exp, 0)

                if action == "buy":
                    pnl += intrinsic * qty
                else:
                    pnl -= intrinsic * qty
            pnls.append(pnl)

        pnls_arr = np.array(pnls)
        max_loss = float(np.min(pnls_arr))
        max_profit = float(np.max(pnls_arr))

        # Find breakevens (where PnL crosses zero)
        breakevens = []
        for i in range(len(pnls_arr) - 1):
            if pnls_arr[i] * pnls_arr[i + 1] < 0:
                # Linear interpolation
                frac = -pnls_arr[i] / (pnls_arr[i + 1] - pnls_arr[i])
                be = float(test_range[i] + frac * (test_range[i + 1] - test_range[i]))
                breakevens.append(round(be, 2))

        return SpreadPricing(
            net_premium=round(net_premium, 2),
            max_loss=round(max_loss, 2),
            max_profit=round(max_profit, 2),
            breakevens=breakevens,
        )

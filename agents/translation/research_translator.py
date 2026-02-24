"""
Research Translator.

Extracts key findings (volatility outlook, sentiment, price targets)
from research text and produces structured takeaways for the trading system.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger(__name__)


# Keyword patterns for extraction
PATTERNS = {
    "bullish": re.compile(r"\b(bullish|upside|buy|accumulate|outperform|overweight|rally)\b", re.I),
    "bearish": re.compile(r"\b(bearish|downside|sell|underperform|underweight|decline|crash)\b", re.I),
    "volatility": re.compile(r"\b(volatil(?:ity|e)|vix|iv|implied vol|realized vol|vol spike)\b", re.I),
    "target_price": re.compile(r"(?:target\s*(?:price)?|tp|objective)[:\s]*₹?\s*(\d[\d,]*(?:\.\d+)?)", re.I),
    "stop_loss": re.compile(r"(?:stop.?loss|sl|stop)[:\s]*₹?\s*(\d[\d,]*(?:\.\d+)?)", re.I),
    "support": re.compile(r"(?:support)[:\s]*₹?\s*(\d[\d,]*(?:\.\d+)?)", re.I),
    "resistance": re.compile(r"(?:resistance)[:\s]*₹?\s*(\d[\d,]*(?:\.\d+)?)", re.I),
}


@dataclass
class ResearchTakeaway:
    """Structured takeaway from research text."""
    sentiment: str              # bullish, bearish, neutral
    sentiment_score: float      # -1.0 to 1.0
    volatility_mentioned: bool
    price_targets: list[float]
    stop_losses: list[float]
    support_levels: list[float]
    resistance_levels: list[float]
    key_phrases: list[str]
    summary: str


class ResearchTranslator:
    """Extract structured trading signals from research text."""

    def translate(self, text: str, source: str = "unknown") -> ResearchTakeaway:
        """
        Parse research text and extract trading-relevant information.

        Parameters
        ----------
        text   : Raw research text (report, note, commentary)
        source : Source identifier (broker name, publication)
        """
        if not text or not text.strip():
            return ResearchTakeaway(
                sentiment="neutral", sentiment_score=0.0,
                volatility_mentioned=False,
                price_targets=[], stop_losses=[],
                support_levels=[], resistance_levels=[],
                key_phrases=[], summary="No research text provided",
            )

        bull_count = len(PATTERNS["bullish"].findall(text))
        bear_count = len(PATTERNS["bearish"].findall(text))
        vol_mentioned = bool(PATTERNS["volatility"].search(text))

        targets = [float(m.replace(",", "")) for m in PATTERNS["target_price"].findall(text)]
        stops = [float(m.replace(",", "")) for m in PATTERNS["stop_loss"].findall(text)]
        supports = [float(m.replace(",", "")) for m in PATTERNS["support"].findall(text)]
        resistances = [float(m.replace(",", "")) for m in PATTERNS["resistance"].findall(text)]

        # Sentiment scoring
        total = bull_count + bear_count
        if total == 0:
            sentiment_score = 0.0
            sentiment = "neutral"
        else:
            sentiment_score = (bull_count - bear_count) / total
            if sentiment_score > 0.2:
                sentiment = "bullish"
            elif sentiment_score < -0.2:
                sentiment = "bearish"
            else:
                sentiment = "neutral"

        # Extract key phrases (sentences with keywords)
        sentences = re.split(r'[.!?\n]+', text)
        key_phrases = []
        for s in sentences:
            s = s.strip()
            if len(s) < 10:
                continue
            if any(p.search(s) for p in PATTERNS.values()):
                key_phrases.append(s[:120])
            if len(key_phrases) >= 5:
                break

        summary = (
            f"Source: {source} | Sentiment: {sentiment} ({sentiment_score:+.2f}) | "
            f"Targets: {len(targets)} | Supports: {len(supports)} | "
            f"{'Vol mentioned' if vol_mentioned else 'No vol signal'}"
        )

        logger.info("Research translated from %s: %s", source, sentiment)

        return ResearchTakeaway(
            sentiment=sentiment,
            sentiment_score=round(sentiment_score, 2),
            volatility_mentioned=vol_mentioned,
            price_targets=targets,
            stop_losses=stops,
            support_levels=supports,
            resistance_levels=resistances,
            key_phrases=key_phrases,
            summary=summary,
        )

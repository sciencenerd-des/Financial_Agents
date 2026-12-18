"""Unit tests for Research Translator."""
import pytest
from agents.translation.research_translator import ResearchTranslator


@pytest.fixture
def translator():
    return ResearchTranslator()


class TestSentiment:

    def test_bullish_text(self, translator):
        text = "We maintain a bullish stance on NIFTY. Buy on dips. Accumulate for the rally ahead."
        r = translator.translate(text)
        assert r.sentiment == "bullish"
        assert r.sentiment_score > 0

    def test_bearish_text(self, translator):
        text = "Markets face significant downside risk. Sell positions. Bearish outlook for Q2. Expect decline."
        r = translator.translate(text)
        assert r.sentiment == "bearish"
        assert r.sentiment_score < 0

    def test_neutral_text(self, translator):
        text = "Markets remained range-bound today with mixed signals from global cues."
        r = translator.translate(text)
        assert r.sentiment == "neutral"


class TestExtraction:

    def test_price_targets(self, translator):
        text = "Our target price: 22500 with stop loss: 21800."
        r = translator.translate(text)
        assert 22500.0 in r.price_targets
        assert 21800.0 in r.stop_losses

    def test_support_resistance(self, translator):
        text = "Key support: 21900. Resistance: 22200."
        r = translator.translate(text)
        assert 21900.0 in r.support_levels
        assert 22200.0 in r.resistance_levels

    def test_volatility_detection(self, translator):
        text = "Implied volatility spiked to 25% suggesting a vol spike ahead."
        r = translator.translate(text)
        assert r.volatility_mentioned is True

    def test_no_vol_mentioned(self, translator):
        text = "NIFTY closed at 22000 today."
        r = translator.translate(text)
        assert r.volatility_mentioned is False


class TestEdgeCases:

    def test_empty_text(self, translator):
        r = translator.translate("")
        assert r.sentiment == "neutral"
        assert r.sentiment_score == 0.0

    def test_key_phrases(self, translator):
        text = "Our bullish target is 23000. We expect a rally from support at 21500. Volatility remains low."
        r = translator.translate(text)
        assert len(r.key_phrases) >= 2

    def test_summary_contains_source(self, translator):
        r = translator.translate("Buy NIFTY for upside", source="MotilalOswal")
        assert "MotilalOswal" in r.summary

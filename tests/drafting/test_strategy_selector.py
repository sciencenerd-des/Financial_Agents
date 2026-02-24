"""Unit tests for the Strategy Selection Matrix."""
import pytest

from agents.drafting.strategy_selector import (
    StrategySelector,
    SELECTION_MATRIX,
    REGIME_BUCKET_MAP,
    FALLBACK_STRATEGY,
)


@pytest.fixture
def selector():
    return StrategySelector()


class TestRegimeBucket:

    def test_trending_regimes(self, selector):
        assert selector.bucket_regime("Bull_Trending") == "trending"
        assert selector.bucket_regime("Bear_Trending") == "trending"

    def test_volatile_regimes(self, selector):
        assert selector.bucket_regime("Bull_Volatile") == "volatile"
        assert selector.bucket_regime("Bear_Volatile") == "volatile"
        assert selector.bucket_regime("Transition") == "volatile"

    def test_quiet_regimes(self, selector):
        assert selector.bucket_regime("Range_Quiet") == "quiet"
        assert selector.bucket_regime("Unknown") == "quiet"

    def test_unknown_defaults_quiet(self, selector):
        assert selector.bucket_regime("SomethingNew") == "quiet"


class TestMatrixCoverage:

    def test_all_27_combos_covered(self):
        """Every bias × bucket × horizon combination should be in the matrix."""
        biases = ["bullish", "bearish", "neutral"]
        buckets = ["trending", "volatile", "quiet"]
        horizons = ["intraday", "swing", "positional"]
        for b in biases:
            for bk in buckets:
                for h in horizons:
                    assert (b, bk, h) in SELECTION_MATRIX, f"Missing: ({b}, {bk}, {h})"


class TestSelection:

    def test_bullish_trending_intraday(self, selector):
        rec = selector.select("bullish", "Bull_Trending", "intraday")
        assert rec.strategy == "bull_call_spread"
        assert rec.confidence_modifier > 0  # trending boost

    def test_bearish_volatile_swing(self, selector):
        rec = selector.select("bearish", "Bear_Volatile", "swing")
        assert rec.strategy == "bear_put_spread"
        assert rec.confidence_modifier < 0  # volatile penalty

    def test_neutral_quiet_intraday(self, selector):
        rec = selector.select("neutral", "Range_Quiet", "intraday")
        assert rec.strategy == "iron_butterfly"
        assert rec.confidence_modifier == 0.0

    def test_neutral_volatile_intraday_is_straddle(self, selector):
        rec = selector.select("neutral", "Bull_Volatile", "intraday")
        assert rec.strategy == "long_straddle"

    def test_fallback_on_unknown_key(self, selector):
        """An unknown regime should bucket to 'quiet' and still produce a valid strategy."""
        rec = selector.select("bullish", "SomeWeirdRegime", "intraday")
        assert rec.strategy in SELECTION_MATRIX.values() or rec.strategy == FALLBACK_STRATEGY

    def test_recommendation_has_rationale(self, selector):
        rec = selector.select("bearish", "Bear_Trending", "positional")
        assert "bearish" in rec.rationale
        assert "Bear_Trending" in rec.rationale

import os
import pytest
import numpy as np
from agents.perception.regime_classifier import RegimeClassifier

@pytest.fixture
def classifier():
    return RegimeClassifier(n_regimes=3, random_state=42)

@pytest.fixture
def generate_synthetic_data():
    """Generates synthetic historical data for 7 features and 3 distinct regimes."""
    np.random.seed(42)
    n_samples = 200
    
    # Regime 0: Low vol, positive drift
    r0 = {
        "return_momentum_5d": np.random.normal(0.02, 0.01, n_samples),
        "realized_vol_20d": np.random.normal(0.12, 0.02, n_samples),
        "iv_percentile_rank": np.random.normal(0.2, 0.1, n_samples),
        "volume_ratio": np.random.normal(0.9, 0.1, n_samples),
        "breadth_ratio": np.random.normal(1.2, 0.2, n_samples),
        "pcr_oi": np.random.normal(0.8, 0.1, n_samples),
        "order_book_imbalance": np.random.normal(0.1, 0.05, n_samples),
    }

    # Regime 1: High vol, negative drift
    r1 = {
        "return_momentum_5d": np.random.normal(-0.03, 0.04, n_samples),
        "realized_vol_20d": np.random.normal(0.35, 0.05, n_samples),
        "iv_percentile_rank": np.random.normal(0.8, 0.1, n_samples),
        "volume_ratio": np.random.normal(1.5, 0.2, n_samples),
        "breadth_ratio": np.random.normal(0.5, 0.2, n_samples),
        "pcr_oi": np.random.normal(1.5, 0.2, n_samples),
        "order_book_imbalance": np.random.normal(-0.2, 0.1, n_samples),
    }

    def to_dicts(regime_data):
        return [
            {
                "return_momentum_5d": regime_data["return_momentum_5d"][i],
                "realized_vol_20d": regime_data["realized_vol_20d"][i],
                "iv_percentile_rank": regime_data["iv_percentile_rank"][i],
                "volume_ratio": regime_data["volume_ratio"][i],
                "breadth_ratio": regime_data["breadth_ratio"][i],
                "pcr_oi": regime_data["pcr_oi"][i],
                "order_book_imbalance": regime_data["order_book_imbalance"][i],
            }
            for i in range(n_samples)
        ]

    return to_dicts(r0) + to_dicts(r1) + to_dicts(r0)

def test_classifier_untrained(classifier):
    features = {
        "return_momentum_5d": 0.01,
        "realized_vol_20d": 0.15,
        "iv_percentile_rank": 0.3,
        "volume_ratio": 1.0,
        "breadth_ratio": 1.0,
        "pcr_oi": 1.0,
        "order_book_imbalance": 0.0,
    }
    pred = classifier.predict_regime(features)
    assert pred["regime"] == "Unknown"
    assert pred["probability"] == 0.0
    assert not pred["is_transition"]

def test_hmm_training(classifier, generate_synthetic_data):
    classifier.train(generate_synthetic_data)
    assert classifier.is_trained
    assert classifier.feature_means is not None
    assert classifier.feature_stds is not None

def test_hmm_prediction(classifier, generate_synthetic_data):
    classifier.train(generate_synthetic_data)
    
    # Predict a low vol state
    low_vol_features = {
        "return_momentum_5d": 0.02,
        "realized_vol_20d": 0.12,
        "iv_percentile_rank": 0.2,
        "volume_ratio": 0.9,
        "breadth_ratio": 1.2,
        "pcr_oi": 0.8,
        "order_book_imbalance": 0.1,
    }
    
    pred1 = classifier.predict_regime(low_vol_features)
    assert "regime" in pred1
    assert "probability" in pred1
    
    # Predict a high vol state (exactly matching synthetic Regime 1 means)
    high_vol_features = {
        "return_momentum_5d": -0.03,
        "realized_vol_20d": 0.35,
        "iv_percentile_rank": 0.8,
        "volume_ratio": 1.5,
        "breadth_ratio": 0.5,
        "pcr_oi": 1.5,
        "order_book_imbalance": -0.2,
    }
    
    pred2 = classifier.predict_regime(high_vol_features)
    assert "regime" in pred2
    assert "probability" in pred2
    
    # Ensure state IDs are within valid bounds
    assert 0 <= pred1["state_id"] < classifier.n_regimes
    assert 0 <= pred2["state_id"] < classifier.n_regimes

def test_model_serialization(classifier, generate_synthetic_data, tmp_path):
    classifier.train(generate_synthetic_data)
    
    model_path = tmp_path / "hmm_model.pkl"
    classifier.save_model(str(model_path))
    
    assert os.path.exists(model_path)
    
    new_classifier = RegimeClassifier()
    loaded = new_classifier.load_model(str(model_path))
    
    assert loaded
    assert new_classifier.is_trained
    assert np.allclose(classifier.feature_means, new_classifier.feature_means)
    assert np.allclose(classifier.feature_stds, new_classifier.feature_stds)

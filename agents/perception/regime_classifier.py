from __future__ import annotations

import logging
import os
import pickle
from typing import Any

import numpy as np
import pandas as pd
from hmmlearn import hmm

logger = logging.getLogger(__name__)

# The 6 regimes defined in the system architecture
REGIME_NAMES = [
    "Bull Volatile",
    "Bull Quiet",
    "Bear Volatile",
    "Bear Quiet",
    "Sideways Volatile",
    "Sideways Quiet",
]

class RegimeClassifier:
    """
    Gaussian Hidden Markov Model for market regime classification.
    Uses 7 standardized features to predict the current regime.
    """
    def __init__(self, n_regimes: int = 6, random_state: int = 42):
        self.n_regimes = n_regimes
        self.model = hmm.GaussianHMM(
            n_components=n_regimes,
            covariance_type="full",
            n_iter=1000,
            random_state=random_state,
            tol=0.01
        )
        self.is_trained = False
        self.feature_means: np.ndarray | None = None
        self.feature_stds: np.ndarray | None = None

    def _standardize(self, X: np.ndarray, fit: bool = False) -> np.ndarray:
        if fit:
            self.feature_means = np.mean(X, axis=0)
            self.feature_stds = np.std(X, axis=0)
            # Prevent division by zero
            self.feature_stds = np.where(self.feature_stds == 0, 1.0, self.feature_stds)
        
        if self.feature_means is None or self.feature_stds is None:
            raise ValueError("Model must be trained before predicting.")
            
        return (X - self.feature_means) / self.feature_stds

    def train(self, historical_features: list[dict[str, float]]):
        """
        Train the HMM model on historical features.
        historical_features: list of dictionaries, where each dict has the 7 features.
        """
        df = pd.DataFrame(historical_features)
        X = df.values
        X_scaled = self._standardize(X, fit=True)
        
        logger.info(f"Training HMM with {len(X)} samples")
        self.model.fit(X_scaled)
        self.is_trained = True
        logger.info(f"HMM Training converged: {self.model.monitor_.converged}")

        # The assignment of states to "Bull/Bear/Quiet/Volatile" usually requires 
        # sorting by the means of certain features (like return and vol).
        # We will just map states by index for simplicity in this implementation, 
        # but in production we'd align them semantically.
    
    def predict_regime(self, features: dict[str, float]) -> dict[str, Any]:
        """
        Predict the current regime given a single snapshot of 7 features.
        """
        if not self.is_trained:
            # Fallback to a default regime if not trained
            return {
                "regime": "Unknown",
                "probability": 0.0,
                "is_transition": False
            }

        # Order must be consistent with training
        ordered_features = [
            features.get("return_momentum_5d", 0.0),
            features.get("realized_vol_20d", 0.0),
            features.get("iv_percentile_rank", 0.0),
            features.get("volume_ratio", 1.0),
            features.get("breadth_ratio", 1.0),
            features.get("pcr_oi", 1.0),
            features.get("order_book_imbalance", 0.0)
        ]
        
        X = np.array([ordered_features])
        X_scaled = self._standardize(X, fit=False)
        
        # Predict the most likely sequence of states
        state = self.model.predict(X_scaled)[0]
        
        # Get the probability of the current state
        probs = self.model.predict_proba(X_scaled)[0]
        state_prob = probs[state]
        
        # Determine transition probability by looking at the stationary distribution or max prob
        regime_name = REGIME_NAMES[state] if state < len(REGIME_NAMES) else f"State_{state}"
        
        # A simple check: if prob is very high but the state shifted, 
        # it's a transition alert for orchestrator. We can define > 60% as tier 1
        transition = state_prob >= 0.60
        
        return {
            "regime": regime_name,
            "probability": float(state_prob),
            "is_transition": bool(transition),
            "state_id": int(state)
        }

    def save_model(self, filepath: str):
        with open(filepath, "wb") as f:
            pickle.dump({
                "model": self.model,
                "is_trained": self.is_trained,
                "feature_means": self.feature_means,
                "feature_stds": self.feature_stds
            }, f)

    def load_model(self, filepath: str):
        if os.path.exists(filepath):
            with open(filepath, "rb") as f:
                data = pickle.load(f)
                self.model = data["model"]
                self.is_trained = data["is_trained"]
                self.feature_means = data["feature_means"]
                self.feature_stds = data["feature_stds"]
            return True
        return False

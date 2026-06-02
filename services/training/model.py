"""PlayLens Phase-2 affect model.

A dependency-light (numpy + stdlib only) model that learns continuous affect
axes (engagement / frustration / joy) via weighted ridge regression and
multilabel cognitive states via per-tag logistic regression. The trained
artifact is plain JSON so on-device inference needs no ML dependencies.

Public API:
    class AffectModel:
        fit(data, *, distill_weight=0.3, gold_weight=1.0, l2=1.0, state_iters=300) -> AffectModel
        predict(X) -> (axes (n,3) clipped 0..1, state_probs (n,4) 0..1)
        to_dict() -> dict   /   from_dict(d) -> AffectModel
        save(path)          /   load(path) -> AffectModel
"""

from __future__ import annotations

import json
from typing import Any

import numpy as np

from training.dataset import AXES, STATE_TAGS

# source reliability weights (player labels trusted more than designer labels)
_SOURCE_W = {"player": 1.0, "designer": 0.6}
_DEFAULT_SOURCE_W = 1.0


class AffectModel:
    """Weighted-ridge affect regressor + per-tag logistic state classifier."""

    def __init__(self) -> None:
        self.feature_names: list[str] = []
        # axis_weights: (3, d+1) -> per-axis ridge weights incl. bias as last col
        self.axis_weights: np.ndarray = np.zeros((len(AXES), 0))
        # state_weights: (4, d+1) -> per-tag logistic weights incl. bias as last col
        self.state_weights: np.ndarray = np.zeros((len(STATE_TAGS), 0))
        self.feat_mean: np.ndarray = np.zeros(0)
        self.feat_std: np.ndarray = np.ones(0)
        self.meta: dict[str, Any] = {}

    # ------------------------------------------------------------------ #
    # internal helpers
    # ------------------------------------------------------------------ #
    def _standardize(self, X: np.ndarray) -> np.ndarray:
        """Apply stored standardization and append a bias column of ones."""
        X = np.asarray(X, dtype=float)
        if X.ndim == 1:
            X = X.reshape(1, -1)
        # guard against zero-variance features (std stored as 1.0 in that case)
        Xs = (X - self.feat_mean) / self.feat_std
        bias = np.ones((Xs.shape[0], 1), dtype=float)
        return np.concatenate([Xs, bias], axis=1)

    # ------------------------------------------------------------------ #
    # training
    # ------------------------------------------------------------------ #
    def fit(
        self,
        data: dict,
        *,
        distill_weight: float = 0.3,
        gold_weight: float = 1.0,
        l2: float = 1.0,
        state_iters: int = 300,
    ) -> "AffectModel":
        """Fit the model on the (already train-restricted) vectorize() dict."""
        X = np.asarray(data["X"], dtype=float)
        self.feature_names = list(data["feature_names"])
        n, d = X.shape

        # --- standardization stats (guard zero variance) ---
        self.feat_mean = X.mean(axis=0)
        std = X.std(axis=0)
        std[std == 0.0] = 1.0
        self.feat_std = std

        Xb = self._standardize(X)  # (n, d+1)
        dim = Xb.shape[1]

        # ridge penalty matrix: penalize all weights except the bias column
        reg = l2 * np.eye(dim)
        reg[-1, -1] = 0.0

        y_gold = np.asarray(data["y_gold"], dtype=float)        # (n, 3) nan where absent
        y_teacher = np.asarray(data["y_teacher"], dtype=float)  # (n, 3) nan where null
        is_gold = np.asarray(data["is_gold"], dtype=bool)       # (n,)
        conf = np.asarray(data["conf"], dtype=float)            # (n,)
        sources = list(data["source"])
        source_w = np.array(
            [_SOURCE_W.get(s, _DEFAULT_SOURCE_W) for s in sources], dtype=float
        )

        # --- AXES: weighted ridge via normal equations, per axis ---
        self.axis_weights = np.zeros((len(AXES), dim), dtype=float)
        for j in range(len(AXES)):
            gold_j = y_gold[:, j]
            teach_j = y_teacher[:, j]
            has_gold_j = ~np.isnan(gold_j)

            # target: gold if present else teacher
            target = np.where(has_gold_j, gold_j, teach_j)

            # weight: gold rows -> gold_weight*source_w*conf ; else distill_weight
            w = np.where(
                has_gold_j,
                gold_weight * source_w * conf,
                distill_weight,
            )
            # zero out rows with no usable target for this axis
            usable = has_gold_j | (~np.isnan(teach_j))
            w = np.where(usable, w, 0.0)
            # neutralize nan targets so they don't poison the math (weight is 0 anyway)
            target = np.where(np.isnan(target), 0.0, target)
            w = np.clip(w, 0.0, None)

            # normal equations: (Xt W X + reg) beta = Xt W y
            Wd = w[:, None]
            XtWX = Xb.T @ (Wd * Xb)
            XtWy = Xb.T @ (w * target)
            try:
                beta = np.linalg.solve(XtWX + reg, XtWy)
            except np.linalg.LinAlgError:
                beta = np.linalg.lstsq(XtWX + reg, XtWy, rcond=None)[0]
            self.axis_weights[j] = beta

        # --- STATES: per-tag logistic regression via gradient descent ---
        Y_states = np.asarray(data["Y_states"], dtype=float)    # (n, 4)
        has_states = np.asarray(data["has_states"], dtype=bool)  # (n,)
        self.state_weights = np.zeros((len(STATE_TAGS), dim), dtype=float)

        train_mask = has_states
        if train_mask.any():
            Xs = Xb[train_mask]                 # (m, d+1)
            m = Xs.shape[0]
            lr = 0.5
            l2_state = l2 / max(m, 1)
            for k in range(len(STATE_TAGS)):
                y = Y_states[train_mask, k]     # (m,) 0/1
                beta = np.zeros(dim, dtype=float)
                for _ in range(int(state_iters)):
                    z = Xs @ beta
                    p = 1.0 / (1.0 + np.exp(-np.clip(z, -30.0, 30.0)))
                    grad = Xs.T @ (p - y) / m
                    # L2 on all but bias
                    grad[:-1] += l2_state * beta[:-1]
                    beta -= lr * grad
                self.state_weights[k] = beta

        self.meta = {
            "n_train": int(n),
            "n_features": int(d),
            "axes": list(AXES),
            "state_tags": list(STATE_TAGS),
            "distill_weight": float(distill_weight),
            "gold_weight": float(gold_weight),
            "l2": float(l2),
            "state_iters": int(state_iters),
            "n_gold": int(is_gold.sum()),
            "n_state_train": int(train_mask.sum()),
        }
        return self

    # ------------------------------------------------------------------ #
    # inference
    # ------------------------------------------------------------------ #
    def predict(self, X: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Predict (axes (n,3) clipped 0..1, state_probs (n,4) 0..1) from RAW X."""
        Xb = self._standardize(X)  # (n, d+1)

        axes = Xb @ self.axis_weights.T          # (n, 3)
        axes = np.clip(axes, 0.0, 1.0)

        z = Xb @ self.state_weights.T            # (n, 4)
        state_probs = 1.0 / (1.0 + np.exp(-np.clip(z, -30.0, 30.0)))
        state_probs = np.clip(state_probs, 0.0, 1.0)
        return axes, state_probs

    # ------------------------------------------------------------------ #
    # serialization
    # ------------------------------------------------------------------ #
    def to_dict(self) -> dict:
        """Return a JSON-serializable artifact (lists, not ndarrays)."""
        return {
            "feature_names": list(self.feature_names),
            "axis_weights": self.axis_weights.tolist(),
            "state_weights": self.state_weights.tolist(),
            "feat_mean": self.feat_mean.tolist(),
            "feat_std": self.feat_std.tolist(),
            "axes": list(AXES),
            "state_tags": list(STATE_TAGS),
            "meta": dict(self.meta),
        }

    @classmethod
    def from_dict(cls, d: dict) -> "AffectModel":
        m = cls()
        m.feature_names = list(d.get("feature_names", []))
        m.axis_weights = np.asarray(d.get("axis_weights", []), dtype=float)
        m.state_weights = np.asarray(d.get("state_weights", []), dtype=float)
        m.feat_mean = np.asarray(d.get("feat_mean", []), dtype=float)
        m.feat_std = np.asarray(d.get("feat_std", []), dtype=float)
        m.meta = dict(d.get("meta", {}))
        return m

    def save(self, path: str) -> None:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(self.to_dict(), f, indent=2)

    @classmethod
    def load(cls, path: str) -> "AffectModel":
        with open(path, encoding="utf-8") as f:
            return cls.from_dict(json.load(f))

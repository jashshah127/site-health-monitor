"""Endpoint models: when is this cleaning step done?

v1, the edge rule live since go-live: end the step once the smoothed sensor reading stays under a
threshold for a hold time, then add a fixed margin. Simple and robust, but it trusts the raw reading,
so a sensor zero that creeps up (fouling) or a product the sensor under-reads moves its calls.

v2, the new stack, physics first: fit the washout curve to the first two minutes of the step after
subtracting the sensor zero measured on fresh water at the start of the cycle. Learn only what the
physics can't know: how strongly the sensor responds to each product, keyed on its spectral
signature (a small gradient-boosted model). Then add a safety margin set by conformal calibration on
held-out weeks, so early calls stay rare by construction.

The guard: a conformal margin only covers the conditions it was calibrated on. If a step's spectral
signature is farther than GUARD_DISTANCE from every signature in the training data, v2 abstains and
the plant's validated timer recipe runs. A new product needs its own data before v2 decides for it.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from sklearn.ensemble import GradientBoostingRegressor

from . import config as C

LN_THR = float(np.log(C.CLEAN_THRESHOLD))


def legacy_decision(t: np.ndarray, y: np.ndarray, fixed_min: float, p: dict = C.LEGACY) -> float:
    """v1: minutes into the step at which the edge rule ends it."""
    n, h = p["smooth_samples"], p["hold_samples"]
    counts = np.minimum(np.arange(1, y.size + 1), n)
    smooth = np.convolve(y, np.ones(n), mode="full")[: y.size] / counts
    below = (smooth < p["threshold"]).astype(int)
    held = np.convolve(below, np.ones(h, dtype=int), mode="full")[: y.size] >= h
    idx = np.flatnonzero(held & (t * 60.0 >= p["min_s"]))
    if idx.size == 0:
        return float(fixed_min)
    return float(min(fixed_min, t[idx[0]] + p["margin_s"] / 60.0))


def early_fit(t: np.ndarray, y: np.ndarray, zero: float) -> tuple[float, float]:
    """Fit log(reading - zero) over the first two minutes. Intercept = log(gain * c0), slope = -1 / tau."""
    m = t * 60.0 <= C.FIT_WINDOW_S
    z = y[m] - zero
    ok = z > 0.2
    if ok.sum() < 5:
        return float("nan"), float("nan")
    slope, intercept = np.polyfit(t[m][ok], np.log(z[ok]), 1)
    tau_fit = -1.0 / slope if slope < 0 else float("nan")
    return float(intercept), float(tau_fit)


@dataclass
class EndpointModel:
    name: str
    gain_model: GradientBoostingRegressor
    margin: float
    fit_weeks: tuple
    calib_weeks: tuple
    n_fit: int
    n_calib: int
    signatures: np.ndarray  # sorted training signatures, for the guard
    calib_sd: float = 0.0
    band: tuple = (0.0, 0.0)  # 5th and 95th percentiles of the log prediction error

    @property
    def signature_seen(self) -> tuple:
        return float(self.signatures[0]), float(self.signatures[-1])

    def sensor_gain(self, signature) -> np.ndarray:
        return np.exp(self.gain_model.predict(np.asarray(signature, dtype=float).reshape(-1, 1)))

    def distance(self, signature) -> np.ndarray:
        """Distance from each signature to the nearest one in the training data."""
        s = np.asarray(signature, dtype=float).ravel()
        i = np.clip(np.searchsorted(self.signatures, s), 1, len(self.signatures) - 1)
        return np.minimum(np.abs(s - self.signatures[i - 1]), np.abs(s - self.signatures[i]))

    def familiar(self, signature) -> np.ndarray:
        return self.distance(signature) <= C.GUARD_DISTANCE

    def predict_clean_min(self, df: pd.DataFrame) -> np.ndarray:
        log_gain = self.gain_model.predict(df[["signature"]].to_numpy())
        return df["tau_fit"].to_numpy() * (df["log_y0"].to_numpy() - log_gain - LN_THR)

    def decide(self, df: pd.DataFrame, guard: bool = True) -> np.ndarray:
        fixed = df["fixed_min"].to_numpy()
        t = self.predict_clean_min(df) * np.exp(self.margin)
        t = np.where(np.isfinite(t) & (t > 0), t, fixed)
        t = np.clip(t, C.FIT_WINDOW_S / 60.0, fixed)
        if guard:
            t = np.where(self.familiar(df["signature"].to_numpy()), t, fixed)
        return t


def train_endpoint_model(name: str, phases: pd.DataFrame, fit_weeks: tuple, calib_weeks: tuple, seed: int = 0) -> EndpointModel:
    ok = phases["tau_fit"].notna() & phases["log_y0"].notna()
    fit = phases[ok & phases["week"].between(*fit_weeks)]
    cal = phases[ok & phases["week"].between(*calib_weeks)]
    # what the sensor's response must have been, given the true clean time (ground truth from validation runs)
    implied_log_gain = fit["log_y0"] - fit["t_true"] / fit["tau_fit"] - LN_THR
    gbr = GradientBoostingRegressor(n_estimators=150, max_depth=2, learning_rate=0.1, subsample=0.8, random_state=seed)
    gbr.fit(fit[["signature"]].to_numpy(), implied_log_gain.to_numpy())
    model = EndpointModel(name, gbr, 0.0, fit_weeks, calib_weeks, len(fit), len(cal), np.sort(fit["signature"].to_numpy()))
    cal = cal[model.familiar(cal["signature"].to_numpy())]  # the margin covers only what the guard lets through
    model.n_calib = len(cal)
    resid = np.log(cal["t_true"].to_numpy()) - np.log(model.predict_clean_min(cal))
    model.margin = float(np.quantile(resid, C.MARGIN_QUANTILE) + C.MARGIN_BUFFER)
    model.calib_sd = float(np.std(resid))
    model.band = (float(np.quantile(resid, 0.05)), float(np.quantile(resid, 0.95)))
    return model

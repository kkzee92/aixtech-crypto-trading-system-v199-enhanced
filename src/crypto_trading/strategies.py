"""Multi-factor adaptive trading strategies per asset class (v199-enhanced)."""
import numpy as np
import pandas as pd
from typing import Dict, List, Any

def _rsi(series: pd.Series, period: int = 14) -> pd.Series:
    delta = series.diff()
    gain = (delta.where(delta > 0, 0)).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
    rs = gain / loss.replace(0, np.nan)
    return 100 - (100 / (1 + rs))

def _macd_hist(series: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9) -> pd.Series:
    ema_fast = series.ewm(span=fast, adjust=False).mean()
    ema_slow = series.ewm(span=slow, adjust=False).mean()
    macd = ema_fast - ema_slow
    return macd - macd.ewm(span=signal, adjust=False).mean()

def _bb_percent_b(series: pd.Series, period: int = 20, std: float = 2.0) -> pd.Series:
    sma = series.rolling(period).mean()
    std_dev = series.rolling(period).std()
    upper = sma + std * std_dev
    lower = sma - std * std_dev
    return (series - lower) / (upper - lower).replace(0, np.nan)

def _atr(high: pd.Series, low: pd.Series, close: pd.Series, period: int = 14) -> pd.Series:
    tr = pd.concat([high - low, (high - close.shift()).abs(), (low - close.shift()).abs()], axis=1).max(axis=1)
    return tr.rolling(period).mean()

def _adx(high: pd.Series, low: pd.Series, close: pd.Series, period: int = 14) -> pd.Series:
    up = high.diff()
    down = -low.diff()
    plus_dm = np.where((up > down) & (up > 0), up, 0.0)
    minus_dm = np.where((down > up) & (down > 0), down, 0.0)
    tr = pd.concat([high - low, (high - close.shift()).abs(), (low - close.shift()).abs()], axis=1).max(axis=1)
    atr = tr.rolling(period).mean()
    plus_di = 100 * pd.Series(plus_dm).rolling(period).mean() / atr
    minus_di = 100 * pd.Series(minus_dm).rolling(period).mean() / atr
    dx = 100 * (plus_di - minus_di).abs() / (plus_di + minus_di).replace(0, np.nan)
    return dx.rolling(period).mean()

def _awesome_oscillator(high: pd.Series, low: pd.Series) -> pd.Series:
    median = (high + low) / 2
    return median.rolling(5).mean() - median.rolling(34).mean()

def _accelerator_oscillator(high: pd.Series, low: pd.Series) -> pd.Series:
    ao = _awesome_oscillator(high, low)
    return ao - ao.rolling(5).mean()

def _chaikin_oscillator(high: pd.Series, low: pd.Series, close: pd.Series, volume: pd.Series) -> pd.Series:
    adl = (((close - low) - (high - close)) / (high - low).replace(0, np.nan) * volume).cumsum()
    return adl.ewm(span=3).mean() - adl.ewm(span=10).mean()

def _eom_proxy(high: pd.Series, low: pd.Series, volume: pd.Series, period: int = 14) -> pd.Series:
    mid_move = ((high + low) / 2).diff()
    box_ratio = (volume / 100000000) / (high - low).replace(0, np.nan)
    return (mid_move / box_ratio.replace(0, np.nan)).rolling(period).mean()

def _force_index_proxy(close: pd.Series, volume: pd.Series, period: int = 13) -> pd.Series:
    return (close.diff() * volume).ewm(span=period).mean()

def _mass_index_proxy(high: pd.Series, low: pd.Series, period: int = 25) -> pd.Series:
    range_ = high - low
    ema9 = range_.ewm(span=9).mean()
    ema9_2 = ema9.ewm(span=9).mean()
    return (ema9 / ema9_2.replace(0, np.nan)).rolling(period).sum()

def _multi_horizon_trend(close: pd.Series) -> Dict[str, float]:
    periods = [5, 10, 20, 50, 100, 200]
    trends = {}
    for p in periods:
        if len(close) > p:
            sma = close.rolling(p).mean().iloc[-1]
            trends[f"sma_{p}"] = (close.iloc[-1] - sma) / sma if sma != 0 else 0
        else:
            trends[f"sma_{p}"] = 0
    return trends

def _regime(df: pd.DataFrame) -> str:
    atr = _atr(df["high"], df["low"], df["close"]).iloc[-1]
    atr_pct = atr / df["close"].iloc[-1] if df["close"].iloc[-1] != 0 else 0
    ret_vol = df["close"].pct_change().std()
    adx_val = _adx(df["high"], df["low"], df["close"]).iloc[-1]
    if atr_pct > 0.04 or ret_vol > 0.03:
        return "high_vol"
    if adx_val > 25 and atr_pct > 0.015:
        return "volatile_trending"
    if adx_val > 20:
        return "trending"
    return "ranging"

def generate_signals(df: pd.DataFrame, asset_class: str = "major") -> List[Dict[str, Any]]:
    """Generate multi-factor adaptive signals for the given asset class."""
    if len(df) < 50:
        return []
    close = df["close"]
    high = df["high"]
    low = df["low"]
    volume = df["volume"]

    rsi = _rsi(close).iloc[-1]
    macd_h = _macd_hist(close).iloc[-1]
    bb_b = _bb_percent_b(close).iloc[-1]
    atr = _atr(high, low, close).iloc[-1]
    adx = _adx(high, low, close).iloc[-1]
    force = _force_index_proxy(close, volume).iloc[-1]
    mass = _mass_index_proxy(high, low).iloc[-1]
    ao = _awesome_oscillator(high, low).iloc[-1]
    ac = _accelerator_oscillator(high, low).iloc[-1]
    chaikin = _chaikin_oscillator(high, low, close, volume).iloc[-1]
    eom = _eom_proxy(high, low, volume).iloc[-1]

    mh = _multi_horizon_trend(close)
    regime = _regime(df)

    weights = {
        "major": {"trend": 0.35, "mom": 0.25, "vol": 0.15, "mean": 0.15, "volume": 0.10},
        "high_vol": {"trend": 0.20, "mom": 0.40, "vol": 0.20, "mean": 0.10, "volume": 0.10},
        "meme": {"trend": 0.15, "mom": 0.45, "vol": 0.20, "mean": 0.10, "volume": 0.10},
        "stable": {"trend": 0.15, "mom": 0.15, "vol": 0.10, "mean": 0.40, "volume": 0.20},
        "perp": {"trend": 0.30, "mom": 0.25, "vol": 0.20, "mean": 0.15, "volume": 0.10},
    }.get(asset_class, {"trend": 0.25, "mom": 0.25, "vol": 0.20, "mean": 0.20, "volume": 0.10})

    score = 0.0
    score += weights["trend"] * np.tanh(mh.get("sma_20", 0) * 10 + mh.get("sma_50", 0) * 5 + (adx - 25) / 20)
    score += weights["mom"] * np.tanh((rsi - 50) / 20 + macd_h * 5 + ao * 2 + ac * 5)
    score += weights["vol"] * np.tanh((0.02 - atr / close.iloc[-1]) * 20 if close.iloc[-1] else 0)
    score += weights["mean"] * np.tanh((0.5 - bb_b) * 2 - chaikin / 1e6)
    score += weights["volume"] * np.tanh(force / 1e6 + eom * 10)

    z_ret = (close.pct_change().iloc[-1] - close.pct_change().mean()) / close.pct_change().std() if close.pct_change().std() else 0
    if abs(z_ret) > 2.5 or mass > 27 or abs(ao) > 5 or abs(ac) > 2:
        score *= 0.6

    thresh = 0.15
    if regime == "high_vol":
        thresh = 0.25
    elif regime == "trending":
        thresh = 0.10
    if asset_class in ("high_vol", "meme"):
        thresh += 0.05

    signal = "hold"
    if score > thresh:
        signal = "buy"
    elif score < -thresh:
        signal = "sell"

    reason = f"regime={regime}, score={score:.3f}, adx={adx:.1f}, ao={ao:.3f}, ac={ac:.3f}, eom={eom:.3f}"

    return [{
        "timestamp": str(df["timestamp"].iloc[-1]),
        "asset_class": asset_class,
        "signal": signal,
        "score": float(score),
        "regime": regime,
        "indicators": {
            "rsi": float(rsi) if not np.isnan(rsi) else 0,
            "macd_hist": float(macd_h) if not np.isnan(macd_h) else 0,
            "bb_percent_b": float(bb_b) if not np.isnan(bb_b) else 0.5,
            "adx": float(adx) if not np.isnan(adx) else 0,
            "ao": float(ao) if not np.isnan(ao) else 0,
            "ac": float(ac) if not np.isnan(ac) else 0,
            "chaikin": float(chaikin) if not np.isnan(chaikin) else 0,
            "eom": float(eom) if not np.isnan(eom) else 0,
            "force": float(force) if not np.isnan(force) else 0,
            "mass": float(mass) if not np.isnan(mass) else 0,
        },
        "reason": reason,
        "version": "199-enhanced"
    }]

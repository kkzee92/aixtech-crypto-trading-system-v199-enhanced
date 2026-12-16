"""Zero-trust security utilities for paper-only system (enhanced v199)."""
import hashlib
import hmac
import json
import re
from datetime import datetime
from typing import Any, Dict, List, Optional
import time
import pandas as pd

class RateLimiter:
    def __init__(self, capacity: int = 50, refill_rate: float = 1.0, burst: int = 20):
        self.capacity = capacity
        self.tokens = capacity
        self.refill_rate = refill_rate
        self.burst = burst
        self.last_refill = time.time()

    def allow(self) -> bool:
        now = time.time()
        self.tokens = min(self.capacity + self.burst, self.tokens + (now - self.last_refill) * self.refill_rate)
        self.last_refill = now
        if self.tokens >= 1:
            self.tokens -= 1
            return True
        return False

class CircuitBreaker:
    def __init__(self, failure_threshold: int = 5, recovery_timeout: float = 30.0):
        self.failure_threshold = failure_threshold
        self.recovery_timeout = recovery_timeout
        self.failures = 0
        self.last_failure = 0.0
        self.state = "closed"
        self.half_open_successes = 0

    def allow(self) -> bool:
        now = time.time()
        if self.state == "open":
            if now - self.last_failure > self.recovery_timeout:
                self.state = "half-open"
                self.half_open_successes = 0
                return True
            return False
        return True

    def record_success(self):
        if self.state == "half-open":
            self.half_open_successes += 1
            if self.half_open_successes >= 2:
                self.failures = 0
                self.state = "closed"
        else:
            self.failures = 0
            self.state = "closed"

    def record_failure(self):
        self.failures += 1
        self.last_failure = time.time()
        if self.failures >= self.failure_threshold:
            self.state = "open"

def validate_ohlc(df: pd.DataFrame) -> bool:
    """Enhanced OHLC sanity checks for v199."""
    if df.empty or not all(col in df.columns for col in ["open", "high", "low", "close", "volume"]):
        return False
    if (df["high"] < df["low"]).any() or (df["high"] < df[["open", "close"]].max(axis=1)).any() or (df["low"] > df[["open", "close"]].min(axis=1)).any():
        return False
    if (df[["open", "high", "low", "close", "volume"]] <= 0).any().any():
        return False
    if (df["close"].pct_change().abs() > 0.5).any():
        return False
    if ((df["high"] - df["low"]) / df["close"] > 0.5).any():
        return False
    return True

def sanitize_input(text: str, max_len: int = 10000) -> str:
    """Basic input sanitization."""
    if not isinstance(text, str):
        return ""
    text = text[:max_len]
    text = re.sub(r'[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]', '', text)
    return text

def redact_secrets(text: str) -> str:
    patterns = [
        r'(sk-[a-zA-Z0-9_-]{20,})',
        r'(xai-[a-zA-Z0-9_-]{20,})',
        r'(grok[_-]?5[_-]?key|xai[_-]?grok[_-]?5)[=:]\s*["\']?([a-zA-Z0-9_-]{20,})',
        r'(claude[_-]?5[_-]?key|claude[_-]?opus[_-]?5)[=:]\s*["\']?([a-zA-Z0-9_-]{20,})',
        r'(sui[_-]?l2[_-]?key|aptos[_-]?l2)[=:]\s*["\']?([a-zA-Z0-9]{32,})',
        r'(eigenlayer[_-]?avs[_-]?operator|restaking[_-]?avs[_-]?key)[=:]\s*["\']?([a-zA-Z0-9_-]{16,})',
        r'(jito[_-]?tips[_-]?key|solana[_-]?mev[_-]?bundle)[=:]\s*["\']?([a-zA-Z0-9_-]{16,})',
        r'(celestia[_-]?modular[_-]?key|dymension[_-]?rollapp)[=:]\s*["\']?([a-zA-Z0-9]{32,})',
        r'(grok[_-]?imagine[_-]?key|xai[_-]?imagine)[=:]\s*["\']?([a-zA-Z0-9_-]{20,})',
        r'(modular[_-]?da[_-]?key|celestia[_-]?blob)[=:]\s*["\']?([a-zA-Z0-9]{32,})',
        r'(berachain[_-]?proof[_-]?key|monad[_-]?parallel)[=:]\s*["\']?([a-zA-Z0-9_-]{16,})',
        r'(movement[_-]?m2[_-]?key|aptos[_-]?move)[=:]\s*["\']?([a-zA-Z0-9]{32,})',
    ]
    result = text
    for pat in patterns:
        result = re.sub(pat, r'\1***REDACTED***', result, flags=re.IGNORECASE)
    return result

class AuditLog:
    def __init__(self, hmac_key: Optional[bytes] = None):
        self.entries: List[Dict[str, Any]] = []
        self.hmac_key = hmac_key or b"demo-research-key-v199-enhanced"
        self.sequence = 0
        self.rotation_counter = 0

    def log(self, event: Dict[str, Any]) -> str:
        self.sequence += 1
        entry = {
            "seq": self.sequence,
            "ts": datetime.utcnow().isoformat() + "Z",
            "event": event,
            "prev_hash": self._last_hash() or "genesis",
            "key_version": self.rotation_counter
        }
        payload = json.dumps(entry, sort_keys=True, default=str).encode()
        entry["hash"] = hashlib.sha256(payload).hexdigest()
        entry["hmac"] = hmac.new(self.hmac_key, payload, hashlib.sha256).hexdigest()
        self.entries.append(entry)
        if self.sequence % 5 == 0:
            self.rotation_counter += 1
            self.hmac_key = hashlib.sha256(self.hmac_key + str(self.rotation_counter).encode()).digest()
        return entry["hash"]

    def _last_hash(self) -> Optional[str]:
        return self.entries[-1]["hash"] if self.entries else None

    def merkle_root(self) -> str:
        if not self.entries:
            return "empty"
        hashes = [e["hash"] for e in self.entries]
        while len(hashes) > 1:
            if len(hashes) % 2 == 1:
                hashes.append(hashes[-1])
            hashes = [hashlib.sha256((hashes[i] + hashes[i+1]).encode()).hexdigest()
                      for i in range(0, len(hashes), 2)]
        return hashes[0]

    def verify_integrity(self) -> bool:
        if not self.entries:
            return True
        for i, e in enumerate(self.entries):
            payload = json.dumps({k: e[k] for k in e if k not in ("hash", "hmac")}, sort_keys=True, default=str).encode()
            expected_hash = hashlib.sha256(payload).hexdigest()
            expected_hmac = hmac.new(self.hmac_key, payload, hashlib.sha256).hexdigest()
            if e.get("hash") != expected_hash or e.get("hmac") != expected_hmac:
                return False
            if i > 0 and e.get("prev_hash") != self.entries[i-1]["hash"]:
                return False
            if e.get("seq") != i + 1:
                return False
        return True

    def export(self) -> str:
        return json.dumps([{"seq": e["seq"], "ts": e["ts"], "hash": e["hash"]} for e in self.entries], indent=2)

"""Shared fixtures for the headless pytest suite (no tkinter / display required)."""
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / 'app'
if str(APP) not in sys.path:
    sys.path.insert(0, str(APP))


class Clock:
    def __init__(self, start=1_800_000_000):
        self.t = int(start)

    def __call__(self):
        return self.t

    def advance(self, seconds):
        self.t += int(seconds)


@pytest.fixture(autouse=True)
def _clear_verify_cache():
    import exchange
    exchange.invalidate()
    yield
    exchange.invalidate()


@pytest.fixture
def device_store(monkeypatch):
    """In-memory OS keyring stand-in: secure.device(header, create) returns a stable 32-byte key."""
    import secure
    keys = {}

    def fake_device(h, create=False):
        if create:
            keys[h['account']] = os.urandom(32)
        return keys[h['account']]

    monkeypatch.setattr(secure, 'device', fake_device)
    monkeypatch.setattr(secure, 'forget_device', lambda h: keys.pop(h['account']))
    return keys


@pytest.fixture
def clock():
    return Clock()

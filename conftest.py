import pytest


@pytest.fixture(autouse=True)
def _no_real_backoff_sleep(monkeypatch):
    """Retry backoff must never actually wait during tests."""
    try:
        import agent
    except Exception:
        return
    monkeypatch.setattr(agent, "_sleep", lambda seconds: None)

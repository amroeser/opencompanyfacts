"""Direct calls of app.ai in tests stand for a confirmed click. Tests of the lock itself close it again (app.ai.gate)."""
import pytest

from app.ai import gate


@pytest.fixture(autouse=True)
def _confirmed_click(request):
    if request.node.get_closest_marker("ai_lock"):
        yield
        return
    with gate.confirmed():
        yield


def pytest_configure(config):
    config.addinivalue_line("markers", "ai_lock: starts with the cost lock closed, as in production")

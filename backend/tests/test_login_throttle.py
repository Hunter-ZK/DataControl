from backend.app.core import login_throttle


def test_source_login_admission_is_bounded(monkeypatch):
    monkeypatch.setattr(login_throttle, "_attempts", login_throttle.OrderedDict())
    monkeypatch.setattr(login_throttle, "MAX_PER_SOURCE", 2)
    monkeypatch.setattr(login_throttle, "MAX_SOURCES", 1)
    now = [100.0]
    monkeypatch.setattr(login_throttle, "monotonic", lambda: now[0])
    assert login_throttle.admit("source-a")
    assert login_throttle.admit("source-a")
    assert not login_throttle.admit("source-a")
    assert not login_throttle.admit("source-b")
    now[0] += 61
    assert login_throttle.admit("source-b")

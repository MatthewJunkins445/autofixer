import sys

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows only")


def test_unreadable_process_counts_as_elevated(monkeypatch):
    from autofixer import apps

    if apps.SELF_ELEVATED:
        pytest.skip("test run is elevated")
    apps._elevated_cache.clear()
    monkeypatch.setattr(apps, "window_pid", lambda hwnd: 4242)
    monkeypatch.setattr(apps.kernel32, "OpenProcess", lambda *a: 0)
    assert apps.is_elevated_beyond_us(12345) is True


def test_elevated_token_detected(monkeypatch):
    from autofixer import apps

    if apps.SELF_ELEVATED:
        pytest.skip("test run is elevated")
    apps._elevated_cache.clear()
    monkeypatch.setattr(apps, "window_pid", lambda hwnd: 4243)
    monkeypatch.setattr(apps.kernel32, "OpenProcess", lambda *a: 99)
    monkeypatch.setattr(apps.kernel32, "CloseHandle", lambda h: True)
    monkeypatch.setattr(apps, "_process_elevated", lambda h: True)
    assert apps.is_elevated_beyond_us(12346) is True
    apps._elevated_cache.clear()
    monkeypatch.setattr(apps, "_process_elevated", lambda h: False)
    assert apps.is_elevated_beyond_us(12347) is False

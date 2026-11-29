from types import SimpleNamespace

from wincua_chat.jobs import effective_driver_allow


def test_effective_driver_allow_includes_chrome_and_cli():
    cfg = SimpleNamespace(
        driver=SimpleNamespace(allow=["msedge.exe"]),
        raw={"mcp": {"allow": ["notepad.exe"]}},
    )
    got = effective_driver_allow(cfg, ["calc"])
    assert "chrome.exe" in got
    assert "msedge.exe" in got
    assert "notepad.exe" in got
    assert "calc.exe" in got
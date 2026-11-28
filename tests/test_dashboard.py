"""Dashboard controls: only a local page can press KILL / FREEZE (CSRF and DNS-rebinding defences)."""
from types import SimpleNamespace

from fastapi.testclient import TestClient

from nightshift.agent.runtime import Bus
from nightshift.dashboard.server import CONTROL_HEADER, make_app


def _client(base_url="http://localhost:8765"):
    calls = []
    kill = SimpleNamespace(kill=lambda src: calls.append(("kill", src)), freeze=lambda src: calls.append(("freeze", src)),
                           unfreeze=lambda src: calls.append(("unfreeze", src)), frozen=False,
                           killed=SimpleNamespace(is_set=lambda: False))
    runtime = SimpleNamespace(kill=kill)
    return TestClient(make_app(Bus(), runtime), base_url=base_url), calls


def test_local_page_with_the_control_header_can_kill():
    client, calls = _client()
    assert client.post("/api/kill", headers={CONTROL_HEADER: "1", "Origin": "http://localhost:8765"}).status_code == 200
    assert calls == [("kill", "dashboard KILL button")]


def test_control_without_the_header_is_refused():
    """A cross-site form or fetch without CORS approval cannot add the custom header."""
    client, calls = _client()
    assert client.post("/api/freeze").status_code == 403 and not calls


def test_dns_rebinding_is_refused():
    """attacker.example re-pointed at 127.0.0.1: same-origin to the browser, so the header could be sent,
    but Host and Origin still name the attacker's domain."""
    client, calls = _client(base_url="http://attacker.example:8765")
    r = client.post("/api/unfreeze", headers={CONTROL_HEADER: "1", "Origin": "http://attacker.example:8765"})
    assert r.status_code == 403 and not calls
    assert client.get("/api/events").status_code == 403  # the event stream cannot be read either


def test_foreign_origin_is_refused_even_with_a_local_host():
    client, calls = _client()
    r = client.post("/api/kill", headers={CONTROL_HEADER: "1", "Origin": "https://evil.example"})
    assert r.status_code == 403 and not calls


def test_terminal_view_cannot_be_restyled_by_untrusted_text():
    """An email subject with Rich markup and a terminal escape sequence prints as plain, inert text."""
    from rich.console import Console

    from nightshift.agent.live_print import render
    line = render({"type": "intake_received", "ts": 0, "data": {
        "from": "ceo@evil.example", "subject": "[link=https://evil.example]verify[/link] \x1b[8mhidden [bold red]PAGE[/]"}})
    assert "\x1b" not in line
    console = Console(record=True, width=200, color_system=None)
    console.print(line)
    shown = console.export_text()
    assert "[link=https://evil.example]verify[/link]" in shown  # shown literally, not turned into a link
    assert "[bold red]PAGE[/]" in shown

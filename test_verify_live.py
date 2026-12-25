"""Check startup and fail-closed behavior without contacting a deployment."""

import json
from types import SimpleNamespace

import httpx
import pytest

import verify_live


OK = {"worker": True, "failed_jobs": 0}


@pytest.fixture
def probe(monkeypatch):
    """Route the real CLI logic through an in-memory HTTP transport and clock."""
    clock = 0.0
    calls = []
    responses = []

    def advance(seconds):
        nonlocal clock
        clock += seconds

    def handle(request):
        assert "authorization" not in request.headers
        calls.append((request.method, request.url.path))
        advance(0.25)
        reply = responses.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    client = httpx.Client
    monkeypatch.setattr(verify_live, "URL", "https://demo.invalid")
    monkeypatch.setattr(
        verify_live, "time", SimpleNamespace(monotonic=lambda: clock, sleep=advance)
    )
    monkeypatch.setattr(
        httpx,
        "Client",
        lambda **kw: client(transport=httpx.MockTransport(handle), **kw),
    )
    for key in ("ADMIN_TOKEN", "JWT_SECRET", "WEBHOOK_SECRET"):
        monkeypatch.delenv(key, raising=False)
    return calls, responses


def test_healthy_without_credentials(probe, capsys):
    calls, replies = probe
    replies.append(httpx.Response(200, json=OK))
    verify_live.main(health_only=True)
    report = json.loads(capsys.readouterr().out)
    assert report["first"] == report["requests"][0]
    assert report["first"]["status"] == 200
    assert report["first"]["seconds"] == report["ready_seconds"] == 0.25
    assert report["retries"] == 0
    assert calls == [("GET", "/health")]


@pytest.mark.parametrize("failure", [502, 503, 504, "ConnectError", "ReadTimeout"])
def test_recovery_retains_first_failure(probe, capsys, failure):
    calls, replies = probe
    failed = (
        httpx.Response(failure, text="private gateway body")
        if isinstance(failure, int)
        else getattr(httpx, failure)("private network address")
    )
    replies.extend([failed, httpx.Response(200, json=OK)])
    verify_live.main(health_only=True)
    output = capsys.readouterr().out
    assert "private" not in output
    report = json.loads(output)
    assert report["first"] == {"status": failure, "seconds": 0.25}
    assert report["ready_seconds"] == 4.5
    assert report["retries"] == 1
    assert report["requests"][1]["status"] == 200
    assert calls == [("GET", "/health")] * 2


def test_exhaustion_prevents_all_writes(probe, capsys):
    calls, replies = probe
    replies.extend(httpx.Response(502) for _ in range(3))
    with pytest.raises(SystemExit, match="not ready"):
        verify_live.main()
    report = json.loads(capsys.readouterr().out)
    assert report["first"]["status"] == 502
    assert report["ready_seconds"] is None
    assert report["elapsed_seconds"] == 8.75
    assert report["retries"] == 2
    assert calls == [("GET", "/health")] * 3


@pytest.mark.parametrize(
    "status,body",
    [
        (200, {"worker": False, "failed_jobs": 0}),
        (200, {"worker": True, "failed_jobs": 1}),
        (200, {"worker": 1, "failed_jobs": 0}),
        (200, {"worker": True, "failed_jobs": False}),
        (200, {"worker": True}),
        (200, None),
        (503, {"detail": "private worker failure"}),
        (429, None),
        (302, None),
    ],
)
def test_bad_health_is_not_a_wake_up(probe, capsys, status, body):
    calls, replies = probe
    replies.append(httpx.Response(status, json=body, headers={"Location": "/other"}))
    with pytest.raises(SystemExit, match="not ready"):
        verify_live.main()
    output = capsys.readouterr().out
    assert "private" not in output
    report = json.loads(output)
    assert report["first"]["status"] == status
    assert report["ready_seconds"] is None and report["retries"] == 0
    assert calls == [("GET", "/health")]


def test_startup_retry_does_not_wrap_actor_creation(probe, monkeypatch):
    calls, replies = probe
    monkeypatch.setenv("ADMIN_TOKEN", "synthetic")
    monkeypatch.setenv("WEBHOOK_SECRET", "synthetic")
    replies.extend([httpx.Response(502), httpx.Response(200, json=OK)])
    replies.append(httpx.Response(200, text="Tomato Live"))
    replies.extend(httpx.Response(200, text="asset") for _ in range(8))
    replies.append(httpx.Response(200, text="/static/docs.css"))
    replies.append(httpx.Response(200, json={"paths": {}}))
    replies.append(httpx.Response(502))
    with pytest.raises(AssertionError):
        verify_live.main()
    assert calls[:2] == [("GET", "/health")] * 2
    assert [c for c in calls if c[0] == "POST"] == [("POST", "/api/eval/actors")]


def test_missing_payment_secret_stops_before_actor_creation(probe):
    calls, replies = probe
    replies.append(httpx.Response(200, json=OK))
    with pytest.raises(SystemExit, match="WEBHOOK_SECRET"):
        verify_live.main()
    assert calls == [("GET", "/health")]


@pytest.mark.parametrize(
    "suffix", ["?token=secret", "#secret", "/path", "@elsewhere.invalid"]
)
def test_probe_only_accepts_a_bare_origin(probe, monkeypatch, suffix):
    calls, _ = probe
    monkeypatch.setattr(verify_live, "URL", "https://demo.invalid" + suffix)
    with pytest.raises(ValueError, match="origin"):
        verify_live.main(health_only=True)
    assert not calls

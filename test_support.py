import httpx
import pytest
from support import answer, local_tools


@pytest.mark.parametrize(
    "question,delay",
    [
        ("where is my order?", False),
        ("Track my food", False),
        ("when will it arrive?", False),
        ("why is it late?", True),
        ("still waiting, what happened?", True),
        ("what caused this delay?", True),
    ],
)
def test_local_classifier(question, delay):
    assert ("get_delay" in local_tools(question)) == delay


@pytest.mark.parametrize(
    "name,expected",
    [("get_delay", "model"), ("other_order", "fallback"), ("timeout", "fallback")],
)
def test_tools(name, expected, monkeypatch):
    monkeypatch.setenv("MODEL_ENABLED", "1")
    monkeypatch.setenv("OPENAI_API_KEY", "fixture")

    def provider(url, **kwargs):
        assert kwargs["json"]["tool_choice"] == "required"
        if name == "timeout":
            raise httpx.ReadTimeout("timeout")
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={
                "choices": [
                    {
                        "message": {
                            "tool_calls": [
                                {"function": {"name": name, "arguments": "{}"}}
                            ]
                        }
                    }
                ]
            },
        )

    monkeypatch.setattr(httpx, "post", provider)
    result = answer(
        "why late?",
        dict(
            snapshot=dict(status="READY", location=None, stale=False, eta_seconds=None),
            timeline=[],
            reason="OFFER_TIMEOUT",
        ),
    )
    assert (
        result["mode"] == expected
        and "expired" in result["answer"]
        and "READY" in result["answer"]
    )


@pytest.mark.parametrize(
    "selection",
    [
        ["get_order"],
        ["get_order", "get_order"],
        [],
        ["unknown"],
        ["args"],
        ["malformed"],
        ["429"],
    ],
)
def test_partial_selection(selection, monkeypatch):
    monkeypatch.setenv("MODEL_ENABLED", "1")
    monkeypatch.setenv("OPENAI_API_KEY", "fixture")

    def provider(url, **kwargs):
        calls = [
            dict(
                function=dict(
                    name="get_order" if name == "args" else name,
                    arguments='{"order":"foreign"}' if name == "args" else "{}",
                )
            )
            for name in selection
        ]
        body = (
            {}
            if "malformed" in selection
            else dict(choices=[dict(message=dict(tool_calls=calls))])
        )
        return httpx.Response(
            429 if "429" in selection else 200,
            request=httpx.Request("POST", url),
            json=body,
        )

    monkeypatch.setattr(httpx, "post", provider)
    result = answer(
        "Why is my order delayed?",
        dict(
            snapshot=dict(status="READY", location=None, stale=False, eta_seconds=None),
            timeline=[dict(kind="expired", at="12:00")],
            reason="unexpected",
        ),
    )
    assert result["mode"] == ("model" if "get_order" in selection else "fallback")
    assert result["reason"] == "UNKNOWN" and "12:00" in result["answer"]
    assert result["selected_tools"] == ["get_order", "get_delay", "get_timeline"]


@pytest.mark.parametrize(
    "q",
    ["What is holding up my food?", "Any reason for the wait?", "What is the holdup?"],
)
def test_review_delay(q):
    assert local_tools(q) == ["get_order", "get_delay", "get_timeline"]


@pytest.mark.parametrize(
    "text",
    [
        "What is slowing down my order?",
        "My expected time has passed",
        "My food should be here by now",
        "It was supposed to arrive ten minutes ago",
        "What's taking my dinner so long?",
        "Still no sign of my delivery",
        "The ETA has already passed",
        "What is keeping the rider?",
        "Why hasn't my order arrived yet?",
        "Is the rider running behind schedule?",
    ],
)
def test_late_paraphrases(text):
    assert local_tools(text) == ["get_order", "get_delay", "get_timeline"]


@pytest.mark.parametrize(
    "text",
    [
        "What's my expected arrival time?",
        "Where should I wait for the rider?",
        "How long until it arrives?",
        "What time should my food arrive?",
        "Where is the driver now?",
        "What is my order status?",
    ],
)
def test_tracking_paraphrases(text):
    assert local_tools(text) == ["get_order"]

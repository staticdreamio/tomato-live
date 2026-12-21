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

"""OpenAI and OpenAI-compatible servers name the output limit differently."""
import httpx
import pytest

from app import ai


@pytest.fixture
def server(monkeypatch):
    calls = []

    def run(refuse=None, status=400):
        def post(url, headers, timeout, json):
            calls.append(json)
            req = httpx.Request("POST", url)
            if refuse and refuse in json:
                return httpx.Response(status, text=f"Unsupported parameter: '{refuse}'", request=req)
            return httpx.Response(200, request=req, json={"choices": [{"message": {"content": "ready"}}], "usage": {}})
        monkeypatch.setattr(ai.httpx, "post", post)
        return calls
    return run


def ask(base):
    return ai._openai_compatible("openai_compatible", "k", "m", base, None, [{"role": "user", "content": "x"}], 50)


def test_openai_gets_its_own_parameter(server):
    calls = server(refuse="max_tokens")
    assert ask("https://api.openai.com/v1").text == "ready"
    assert len(calls) == 1 and calls[0]["max_completion_tokens"] == 50 and "max_tokens" not in calls[0]


def test_another_server_is_asked_again_only_when_it_refuses_the_parameter(server):
    calls = server(refuse="max_tokens")
    assert ask("https://llm.example/v1").text == "ready" and [("max_tokens" in c) for c in calls] == [True, False]


def test_other_errors_are_not_repeated(server):
    calls = server(refuse="model")
    with pytest.raises(ai.AIUnavailable):
        ask("https://api.openai.com/v1")
    assert len(calls) == 1

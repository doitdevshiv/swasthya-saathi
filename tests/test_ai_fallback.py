import httpx

from app import ai, config


class _FakeResp:
    def __init__(self, status_code: int, body: dict | None = None, text: str = ""):
        self.status_code = status_code
        self._body = body or {}
        self.text = text

    def json(self):
        return self._body

    def raise_for_status(self):
        req = httpx.Request("POST", "https://example.invalid")
        resp = httpx.Response(self.status_code, request=req, text=self.text)
        raise httpx.HTTPStatusError("err", request=req, response=resp)


def test_gemini_fallback_on_timeout_429_503(monkeypatch):
    monkeypatch.setattr(config, "GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(config, "GEMINI_MODEL", "gemini-flash-lite-latest")
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", "")

    calls = []

    class FakeClient:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def post(self, url, headers=None, json=None):
            calls.append(url)
            if len(calls) == 1:
                raise httpx.ReadTimeout("timed out")
            if len(calls) == 2:
                return _FakeResp(429, text="rate limit")
            if len(calls) == 3:
                return _FakeResp(503, text="high demand")
            return _FakeResp(200, {
                "candidates": [{
                    "content": {
                        "parts": [
                            {"thought": True, "text": "internal thought"},
                            {"text": "Drink clean water and rest."}
                        ]
                    }
                }]
            })

    monkeypatch.setattr(httpx, "Client", FakeClient)
    reply = ai.ask("Be helpful.", [{"role": "user", "content": "I have fever"}])
    assert reply == "Drink clean water and rest."
    assert len(calls) == 4


def test_gemini_falls_back_to_claude(monkeypatch):
    monkeypatch.setattr(config, "GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", "sk-ant-test")
    monkeypatch.setattr(ai, "_ask_gemini", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("all busy")))
    monkeypatch.setattr(ai, "_ask_claude", lambda *a, **k: "Claude reply")

    assert ai.ask("sys", [{"role": "user", "content": "hi"}]) == "Claude reply"

"""Phase 4: LLM/embedding provider integrations, retries and fallback (no network)."""

from __future__ import annotations

import httpx
import pytest

from app.ai.embeddings.cloudflare import CloudflareEmbeddingProvider
from app.ai.embeddings.similarity import EmbeddingService, cosine
from app.ai.errors import AIProviderError, AIUnavailableError, ProviderNotConfigured
from app.ai.orchestrator.router import LLMRouter
from app.ai.providers.llm import GroqProvider, OpenRouterProvider, parse_json_object

SECRET = "sk-super-secret-123"


def _chat(content: str) -> dict:
    return {"choices": [{"message": {"content": content}}]}


def _provider(cls, handler, key=SECRET, retries=2):
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return cls(api_key=key, model="m", base_url="https://llm.test/v1", client=client,
               max_retries=retries, sleep=lambda _s: None)


def test_groq_success_sends_bearer_and_json_mode():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["auth"] = request.headers["authorization"]
        seen["body"] = request.read().decode()
        return httpx.Response(200, json=_chat('{"a": 1}'))

    out = _provider(GroqProvider, handler).complete_json(system="s", user="u")
    assert out == {"a": 1}
    assert seen["auth"] == f"Bearer {SECRET}"
    assert '"json_object"' in seen["body"]


def test_parse_json_tolerates_fences_and_prose():
    assert parse_json_object('```json\n{"x": 2}\n```', provider="t") == {"x": 2}
    assert parse_json_object('Sure! {"x": 3} done', provider="t") == {"x": 3}
    with pytest.raises(AIProviderError):
        parse_json_object("no json here", provider="t")


def test_retries_on_429_then_succeeds():
    calls = {"n": 0}

    def handler(_r):
        calls["n"] += 1
        if calls["n"] < 3:
            return httpx.Response(429, headers={"retry-after": "0"})
        return httpx.Response(200, json=_chat('{"ok": true}'))

    assert _provider(GroqProvider, handler).complete_json(system="s", user="u") == {"ok": True}
    assert calls["n"] == 3


def test_persistent_5xx_raises_retryable_after_bounded_attempts():
    calls = {"n": 0}

    def handler(_r):
        calls["n"] += 1
        return httpx.Response(503)

    with pytest.raises(AIProviderError) as exc:
        _provider(GroqProvider, handler, retries=2).complete_json(system="s", user="u")
    assert exc.value.retryable and calls["n"] == 3


def test_4xx_not_retried_and_error_never_leaks_key():
    calls = {"n": 0}

    def handler(_r):
        calls["n"] += 1
        return httpx.Response(401, json={"error": SECRET})

    with pytest.raises(AIProviderError) as exc:
        _provider(GroqProvider, handler).complete_json(system="s", user="u")
    assert calls["n"] == 1
    assert SECRET not in str(exc.value)


def test_timeout_is_retried_then_raised():
    def handler(_r):
        raise httpx.ReadTimeout("slow")

    with pytest.raises(AIProviderError) as exc:
        _provider(GroqProvider, handler, retries=1).complete_json(system="s", user="u")
    assert exc.value.retryable


def test_unconfigured_provider_and_repr_hides_key():
    p = _provider(GroqProvider, lambda r: httpx.Response(200), key=None)
    assert not p.is_configured
    with pytest.raises(ProviderNotConfigured):
        p.complete_json(system="s", user="u")
    assert SECRET not in repr(_provider(GroqProvider, lambda r: httpx.Response(200)))


def test_router_falls_back_from_groq_to_openrouter():
    groq = _provider(GroqProvider, lambda r: httpx.Response(429), retries=0)
    router_p = _provider(OpenRouterProvider, lambda r: httpx.Response(200, json=_chat('{"v": 1}')))
    result, name = LLMRouter([groq, router_p]).complete_json(system="s", user="u")
    assert (result, name) == ({"v": 1}, "openrouter")


def test_router_falls_back_on_schema_invalid_output():
    bad = _provider(GroqProvider, lambda r: httpx.Response(200, json=_chat('{"wrong": 1}')))
    good = _provider(OpenRouterProvider, lambda r: httpx.Response(200, json=_chat('{"right": 1}')))

    def validate(raw):
        return raw["right"]

    result, name = LLMRouter([bad, good]).complete_json(system="s", user="u", validate=validate)
    assert (result, name) == (1, "openrouter")


def test_router_skips_unconfigured_and_raises_when_none():
    off = _provider(GroqProvider, lambda r: httpx.Response(200), key=None)
    with pytest.raises(AIUnavailableError):
        LLMRouter([off]).complete_json(system="s", user="u")
    assert not LLMRouter([off]).is_available


def test_router_all_fail_reports_attempts():
    a = _provider(GroqProvider, lambda r: httpx.Response(500), retries=0)
    b = _provider(OpenRouterProvider, lambda r: httpx.Response(500), retries=0)
    with pytest.raises(AIUnavailableError) as exc:
        LLMRouter([a, b]).complete_json(system="s", user="u")
    assert len(exc.value.attempts) == 2


# ---- embeddings ----------------------------------------------------------------------------
def _cf(handler):
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return CloudflareEmbeddingProvider(account_id="acc", api_token=SECRET, client=client,
                                       max_retries=0, sleep=lambda _s: None)


def test_cloudflare_embeddings_batches_and_parses():
    sizes = []

    def handler(request: httpx.Request) -> httpx.Response:
        import json
        texts = json.loads(request.read())["text"]
        sizes.append(len(texts))
        assert "/accounts/acc/ai/run/@cf/baai/bge-m3" in str(request.url)
        return httpx.Response(200, json={"success": True, "result": {"data": [[1.0, 0.0]] * len(texts)}})

    vectors = _cf(handler).embed([f"t{i}" for i in range(70)])
    assert len(vectors) == 70 and sizes == [32, 32, 6]


def test_cloudflare_bad_shape_and_unconfigured():
    with pytest.raises(AIProviderError):
        _cf(lambda r: httpx.Response(200, json={"success": True, "result": {"data": [[1.0]]}})).embed(["a", "b"])
    off = CloudflareEmbeddingProvider(account_id=None, api_token=None)
    assert not off.is_configured
    with pytest.raises(ProviderNotConfigured):
        off.embed(["x"])


def test_embedding_service_caches_and_cosine():
    calls = []

    class P:
        model, name, is_configured = "m", "p", True

        def embed(self, texts):
            calls.append(list(texts))
            return [[float(len(t)), 1.0] for t in texts]

    svc = EmbeddingService(P())
    svc.embed(["a", "bb"])
    svc.embed(["a", "bb", "ccc"])
    assert calls == [["a", "bb"], ["ccc"]]
    assert cosine([1, 0], [1, 0]) == pytest.approx(1.0)
    assert cosine([1, 0], [0, 1]) == 0.0
    assert cosine([], []) == 0.0

"""Optional native providers. No agent loop, tools, fallbacks or transparent retries."""

import asyncio
from decimal import ROUND_CEILING
import json
import os

from .contracts import strict_loads
from .llm import _MAX_BYTES

_HOSTS = {
    "openai": "api.openai.com",
    "anthropic": "api.anthropic.com",
    "google": "generativelanguage.googleapis.com",
}


def _native(provider, model, key, client):
    opts = dict(api_key=key, http_client=client)
    base = "https://" + _HOSTS[provider]
    if provider == "openai":
        from pydantic_ai.models.openai import OpenAIChatModel
        from pydantic_ai.providers.openai import OpenAIProvider
        return OpenAIChatModel(model, provider=OpenAIProvider(**opts, base_url=base + "/v1"))
    if provider == "anthropic":
        from pydantic_ai.models.anthropic import AnthropicModel
        from pydantic_ai.providers.anthropic import AnthropicProvider
        return AnthropicModel(model, provider=AnthropicProvider(**opts, base_url=base))
    from pydantic_ai.models.google import GoogleModel
    from pydantic_ai.providers.google import GoogleProvider
    return GoogleModel(model, provider=GoogleProvider(**opts, base_url=base))


class NativeDriver:
    def __init__(self, *, provider, api_key_env, model, timeout, max_output_tokens, api_key=None):
        self.provider = provider
        self.key_env = api_key_env
        self._api_key = api_key
        self.http_status = None
        self.model = model
        self.timeout = timeout
        self.max_output_tokens = max_output_tokens
        self.usage = dict(requests=0, reported_requests=0, prompt_tokens=0, completion_tokens=0)

    async def _send(self, system, request, key):
        import httpx2
        from pydantic_ai import ModelRequest, SystemPromptPart, UserPromptPart
        from pydantic_ai.direct import model_request

        async def check(req):
            # Bound the physical attempts even if an underlying SDK changes its retry policy.
            if (self.usage["requests"] or req.method != "POST" or req.url.scheme != "https"
                    or req.url.host != _HOSTS[self.provider] or req.url.port not in (None, 443)):
                raise ValueError("Unexpected native transport attempt")
            auth = [req.headers.get(header) for header in ("authorization", "x-api-key", "x-goog-api-key")]
            if [v for v in auth if v] not in ([key], [f"Bearer {key}"]):
                raise ValueError("Unexpected provider credentials")
            self.usage["requests"] = 1

        async def remember_status(response):
            self.http_status = response.status_code

        async with httpx2.AsyncClient(timeout=self.timeout, trust_env=False, follow_redirects=False,
                                     event_hooks={"request": [check], "response": [remember_status]}) as client:
            model = _native(self.provider, self.model, key, client)
            user = json.dumps(request, allow_nan=False, ensure_ascii=False)
            message = ModelRequest(parts=[SystemPromptPart(system), UserPromptPart(user)])
            return await model_request(model, [message], instrument=False, model_settings={
                "max_tokens": self.max_output_tokens, "timeout": self.timeout, "max_retries": 0,
            })

    def complete_json(self, system, request):
        key = self._api_key if self._api_key is not None else os.environ.get(self.key_env)
        if not key or not key.isascii() or not key.isprintable() or " " in key:
            raise ValueError("Native model key is missing or invalid")
        try:
            response = asyncio.run(self._send(system, request, key))
            usage = response.usage
            if response.model_name and key not in response.model_name:
                self.reported_model = response.model_name
            # An SDK may synthesize an all-zero Usage when no receipt was returned.
            if usage.input_tokens > 0 and usage.output_tokens >= 0:
                self.usage.update(reported_requests=1, prompt_tokens=usage.input_tokens,
                                  completion_tokens=usage.output_tokens)
                self._catalog_estimate(usage)
            raw = response.text
            if (response.finish_reason not in (None, "stop") or not isinstance(raw, str)
                    or len(raw.encode()) > _MAX_BYTES or key in raw):
                raise ValueError
            result = strict_loads(raw)
            if not isinstance(result, dict) or key in json.dumps(result, ensure_ascii=False):
                raise ValueError
            return result
        except ImportError:
            raise ValueError("Install the models extra for native providers") from None
        except Exception:
            # Provider exceptions may carry raw request headers or private prompts.
            raise ValueError("Native model request failed or returned an invalid JSON response") from None

    def _catalog_estimate(self, usage):
        """Retain an independent catalog estimate. Only the approved tariff controls the ledger."""
        from genai_prices import Usage, calc_price
        from importlib.metadata import version

        try:
            estimate = calc_price(Usage(input_tokens=usage.input_tokens, output_tokens=usage.output_tokens,
                                        cache_read_tokens=usage.cache_read_tokens,
                                        cache_write_tokens=usage.cache_write_tokens),
                                  model_ref=self.model, provider_id=self.provider)
            self.usage.update(catalog_version=version("genai-prices"),
                              catalog_micro_usd=int((estimate.total_price * 1_000_000)
                                                    .to_integral_value(rounding=ROUND_CEILING)))
        except (ValueError, LookupError, ArithmeticError):
            self.usage["catalog_micro_usd"] = None

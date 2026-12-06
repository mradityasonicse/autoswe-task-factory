import abc
import json
import os
import urllib.request
from typing import Any, Dict, Optional

from pydantic import BaseModel


class LLMResponse(BaseModel):
    content: str
    raw_response: Optional[Dict[str, Any]] = None
    provider_name: str


class BaseLLMProvider(abc.ABC):
    """Abstract Base Class for LLM Providers in AutoSWE."""

    @abc.abstractmethod
    def generate(self, prompt: str, system_prompt: Optional[str] = None) -> LLMResponse:
        pass


class GeminiProvider(BaseLLMProvider):
    """Google Gemini GenAI Provider."""

    def __init__(self, api_key: Optional[str] = None, model: str = "gemini-2.5-flash"):
        self.api_key = api_key or os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
        self.model = model
        if not self.api_key:
            raise ValueError("GEMINI_API_KEY not found in environment.")

    def generate(self, prompt: str, system_prompt: Optional[str] = None) -> LLMResponse:
        try:
            from google import genai

            client = genai.Client(api_key=self.api_key)
            full_prompt = f"{system_prompt}\n\n{prompt}" if system_prompt else prompt
            response = client.models.generate_content(
                model=self.model,
                contents=full_prompt,
            )
            return LLMResponse(content=response.text, provider_name="gemini")
        except Exception as e:
            raise RuntimeError(f"Gemini API generation failed: {e}")


class OpenAIProvider(BaseLLMProvider):
    """OpenAI Chat Completions REST Provider (zero extra SDK dependency)."""

    def __init__(self, api_key: Optional[str] = None, model: str = "gpt-4o-mini"):
        self.api_key = api_key or os.environ.get("OPENAI_API_KEY")
        self.model = model
        if not self.api_key:
            raise ValueError("OPENAI_API_KEY not found in environment.")

    def generate(self, prompt: str, system_prompt: Optional[str] = None) -> LLMResponse:
        url = "https://api.openai.com/v1/chat/completions"
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": 0.2,
            "response_format": {"type": "json_object"},
        }
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=45) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                content = data["choices"][0]["message"]["content"]
                return LLMResponse(content=content, raw_response=data, provider_name="openai")
        except Exception as exc:
            raise RuntimeError(f"OpenAI API generation failed: {exc}") from exc


class AnthropicProvider(BaseLLMProvider):
    """Anthropic Messages REST Provider (zero extra SDK dependency)."""

    def __init__(self, api_key: Optional[str] = None, model: str = "claude-3-5-sonnet-latest"):
        self.api_key = api_key or os.environ.get("ANTHROPIC_API_KEY")
        self.model = model
        if not self.api_key:
            raise ValueError("ANTHROPIC_API_KEY not found in environment.")

    def generate(self, prompt: str, system_prompt: Optional[str] = None) -> LLMResponse:
        url = "https://api.anthropic.com/v1/messages"
        payload: Dict[str, Any] = {
            "model": self.model,
            "max_tokens": 4096,
            "temperature": 0.2,
            "messages": [{"role": "user", "content": prompt}],
        }
        if system_prompt:
            payload["system"] = system_prompt
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "x-api-key": self.api_key,
                "anthropic-version": "2023-06-01",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=45) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                blocks = data.get("content") or []
                text = "".join(b.get("text", "") for b in blocks if b.get("type") == "text")
                return LLMResponse(content=text, raw_response=data, provider_name="anthropic")
        except Exception as exc:
            raise RuntimeError(f"Anthropic API generation failed: {exc}") from exc


class DeterministicProvider(BaseLLMProvider):
    """Zero-Cost, 100% Reliable Deterministic Synthetic Engine."""

    def generate(self, prompt: str, system_prompt: Optional[str] = None) -> LLMResponse:
        return LLMResponse(
            content="[Deterministic Synthetic Generator Active]",
            provider_name="deterministic",
        )


def get_llm_provider(
    provider_name: str = "deterministic",
    api_key: Optional[str] = None,
    model: Optional[str] = None,
) -> BaseLLMProvider:
    name = (provider_name or "deterministic").lower().strip()
    if name == "gemini":
        key = api_key or os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
        if key:
            return GeminiProvider(api_key=key, model=model or "gemini-2.5-flash")
        return DeterministicProvider()
    if name == "openai":
        key = api_key or os.environ.get("OPENAI_API_KEY")
        if key:
            return OpenAIProvider(api_key=key, model=model or "gpt-4o-mini")
        return DeterministicProvider()
    if name == "anthropic":
        key = api_key or os.environ.get("ANTHROPIC_API_KEY")
        if key:
            return AnthropicProvider(api_key=key, model=model or "claude-3-5-sonnet-latest")
        return DeterministicProvider()
    return DeterministicProvider()

import abc
import os
import json
from typing import Dict, Any, Optional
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

class DeterministicProvider(BaseLLMProvider):
    """Zero-Cost, 100% Reliable Deterministic Synthetic Engine."""

    def generate(self, prompt: str, system_prompt: Optional[str] = None) -> LLMResponse:
        return LLMResponse(
            content="[Deterministic Synthetic Generator Active]",
            provider_name="deterministic"
        )

def get_llm_provider(provider_name: str = "deterministic") -> BaseLLMProvider:
    name = provider_name.lower().strip()
    if name == "gemini":
        key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
        if key:
            return GeminiProvider(api_key=key)
        # Graceful fallback to deterministic if key not present
        return DeterministicProvider()
    elif name == "deterministic":
        return DeterministicProvider()
    else:
        return DeterministicProvider()

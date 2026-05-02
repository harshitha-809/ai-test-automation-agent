"""
utils/llm_client.py
-------------------
Thin wrapper around the Anthropic Messages API.

Keeping the LLM call isolated here means:
- Swapping models or providers = one file change
- Easy to mock in unit tests
- Token / latency logging in one place
"""

import os
import anthropic
from utils.exceptions import LLMError


class LLMClient:
    """
    Wraps the Anthropic client.
    Model and token limits are read from env vars with sane defaults.
    """

    DEFAULT_MODEL = "claude-3-5-haiku-20241022"
    DEFAULT_MAX_TOKENS = 2048

    def __init__(self):
        api_key = os.getenv("ANTHROPIC_API_KEY")
        if not api_key:
            raise LLMError("ANTHROPIC_API_KEY environment variable is not set.")
        self.client = anthropic.Anthropic(api_key=api_key)
        self.model = os.getenv("LLM_MODEL", self.DEFAULT_MODEL)
        self.max_tokens = int(os.getenv("LLM_MAX_TOKENS", self.DEFAULT_MAX_TOKENS))

    def complete(self, prompt: dict) -> str:
        """
        Send a prompt dict (keys: 'system', 'user') to the API.
        Returns the raw text content of the first response block.
        Raises LLMError on API failure.
        """
        try:
            message = self.client.messages.create(
                model=self.model,
                max_tokens=self.max_tokens,
                system=prompt["system"],
                messages=[{"role": "user", "content": prompt["user"]}],
            )
            return message.content[0].text
        except anthropic.APIStatusError as exc:
            raise LLMError(f"Anthropic API error {exc.status_code}: {exc.message}") from exc
        except anthropic.APIConnectionError as exc:
            raise LLMError(f"Connection error: {exc}") from exc
        except Exception as exc:
            raise LLMError(f"Unexpected LLM error: {exc}") from exc

from __future__ import annotations


class AgentError(Exception):
    """Base exception for expected agent failures."""


class LLMConfigurationError(AgentError):
    """Raised when the DeepSeek API configuration is incomplete."""


class LLMResponseError(AgentError):
    """Raised when the model response cannot be parsed or validated."""

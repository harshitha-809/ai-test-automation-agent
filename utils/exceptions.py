"""
utils/exceptions.py
-------------------
Project-specific exception hierarchy.

Having named exceptions instead of bare ValueError/RuntimeError lets
callers catch exactly what they care about, and makes error logs
immediately meaningful.
"""


class AgentBaseError(Exception):
    """Root exception for all AI Test Agent errors."""


class AnalysisError(AgentBaseError):
    """Raised when the full analysis pipeline fails (e.g. all retries exhausted)."""

    def __init__(self, message: str, request_id: str = ""):
        super().__init__(message)
        self.request_id = request_id


class ParseError(AgentBaseError):
    """Raised when the LLM response cannot be parsed into the expected schema."""


class LLMError(AgentBaseError):
    """Raised on API-level failures (auth, rate-limit, connection, etc.)."""

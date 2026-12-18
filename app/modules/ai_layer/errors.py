"""Gateway errors. Each maps to one HTTP status and a stable error code.

Messages are safe to show to end users: they never include prompts,
provider responses, keys or stack traces.
"""

from __future__ import annotations


class GatewayError(Exception):
    status_code: int = 500
    code: str = "ai_gateway_error"
    message: str = "The AI service could not complete this request."

    def __init__(self, message: str | None = None, *, request_id: str | None = None) -> None:
        self.message = message or self.message
        self.request_id = request_id
        super().__init__(self.message)

    def to_dict(self) -> dict:
        body = {"code": self.code, "detail": self.message}
        if self.request_id:
            body["request_id"] = self.request_id
        return body


class InvalidRequest(GatewayError):
    status_code = 422
    code = "ai_invalid_request"
    message = "The request is not valid."


class ToolNotFound(GatewayError):
    status_code = 404
    code = "ai_tool_not_found"
    message = "This AI tool does not exist."


class ToolDisabled(GatewayError):
    status_code = 403
    code = "ai_tool_disabled"
    message = "This AI tool is currently turned off."


class PermissionDenied(GatewayError):
    status_code = 403
    code = "ai_permission_denied"
    message = "Your role is not allowed to use this AI tool."


class LimitExceeded(GatewayError):
    status_code = 429
    code = "ai_limit_exceeded"
    message = "Your school has reached its AI usage limit. Please contact your administrator."


class CannotAnswer(GatewayError):
    status_code = 422
    code = "ai_cannot_answer"
    message = "This tool cannot answer that request."


class AIProviderError(GatewayError):
    status_code = 503
    code = "ai_provider_unavailable"
    message = "The AI service is temporarily unavailable. Please try again shortly."

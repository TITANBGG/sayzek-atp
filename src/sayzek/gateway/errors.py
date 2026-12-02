"""OpenAI-compatible error models and FastAPI response helpers."""

from fastapi.responses import JSONResponse


class GatewayError(Exception):
    """Structured error mapped to an OpenAI-compatible JSON error envelope."""

    def __init__(
        self,
        *,
        status_code: int,
        message: str,
        error_type: str,
        code: str | None = None,
        param: str | None = None,
        retry_after: str | None = None,
        resets_at: str | None = None,
    ) -> None:
        """Initialize a gateway error with HTTP status, OpenAI error fields, and retry hints."""
        super().__init__(message)
        self.status_code = status_code
        self.message = message
        self.error_type = error_type
        self.code = code
        self.param = param
        self.retry_after = retry_after
        self.resets_at = resets_at


def openai_error_response(
    *,
    status_code: int,
    message: str,
    error_type: str,
    code: str | None = None,
    param: str | None = None,
    retry_after: str | None = None,
    resets_at: str | None = None,
) -> JSONResponse:
    """Build a JSONResponse matching OpenAI's standard error body format."""
    error_body: dict[str, str | None] = {
        "message": message,
        "type": error_type,
        "param": param,
        "code": code,
    }
    if resets_at is not None:
        error_body["resets_at"] = resets_at
    headers = {"Retry-After": retry_after} if retry_after is not None else None
    return JSONResponse(
        status_code=status_code,
        content={"error": error_body},
        headers=headers,
    )


def gateway_error_to_response(exc: GatewayError) -> JSONResponse:
    """Convert a GatewayError exception into an OpenAI-formatted JSONResponse."""
    return openai_error_response(
        status_code=exc.status_code,
        message=exc.message,
        error_type=exc.error_type,
        code=exc.code,
        param=exc.param,
        retry_after=exc.retry_after,
        resets_at=exc.resets_at,
    )

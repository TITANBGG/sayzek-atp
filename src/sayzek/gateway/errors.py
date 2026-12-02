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
    ) -> None:
        """Initialize a gateway error with HTTP status and OpenAI error fields."""
        super().__init__(message)
        self.status_code = status_code
        self.message = message
        self.error_type = error_type
        self.code = code
        self.param = param


def openai_error_response(
    *,
    status_code: int,
    message: str,
    error_type: str,
    code: str | None = None,
    param: str | None = None,
) -> JSONResponse:
    """Build a JSONResponse matching OpenAI's standard error body format."""
    return JSONResponse(
        status_code=status_code,
        content={
            "error": {
                "message": message,
                "type": error_type,
                "param": param,
                "code": code,
            }
        },
    )


def gateway_error_to_response(exc: GatewayError) -> JSONResponse:
    """Convert a GatewayError exception into an OpenAI-formatted JSONResponse."""
    return openai_error_response(
        status_code=exc.status_code,
        message=exc.message,
        error_type=exc.error_type,
        code=exc.code,
        param=exc.param,
    )

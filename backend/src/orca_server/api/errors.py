from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, details: dict | None = None):
        self.status = status
        self.code = code
        self.message = message
        self.details = details


def error_response(status: int, code: str, message: str, details=None) -> JSONResponse:
    body = {"code": code, "message": message}
    if details is not None:
        body["details"] = details
    return JSONResponse(status_code=status, content=body)


def register_errors(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def api_error(_request: Request, error: ApiError):
        return error_response(error.status, error.code, error.message, error.details)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_request: Request, error: RequestValidationError):
        # Validation input can contain credentials or private file paths.
        fields = [{"location": list(item["loc"]), "type": item["type"]} for item in error.errors()]
        return error_response(422, "invalid_request", "Request validation failed", {"fields": fields})

    @app.exception_handler(HTTPException)
    async def http_error(_request: Request, error: HTTPException):
        return error_response(error.status_code, "http_error", str(error.detail))

    @app.exception_handler(SQLAlchemyError)
    async def db_error(_request: Request, _error: SQLAlchemyError):
        return error_response(503, "database_unavailable", "Database operation could not be completed")

    @app.exception_handler(OSError)
    async def storage_error(_request: Request, _error: OSError):
        return error_response(503, "storage_unavailable", "File storage operation failed; retry after recovery")

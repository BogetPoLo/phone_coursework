import logging
import os
import sqlite3
from dataclasses import dataclass
from email.parser import BytesParser
from email.policy import default
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import TypeAdapter, ValidationError
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect
from starlette.responses import JSONResponse

from ..db.repository import DEFAULT_DATABASE, ReferenceRepository, ReferenceUnavailable
from ..services.ocr import InvalidPhoto
from ..services.scan_service import process_scan
from .schemas import ErrorDetails, ProductResponse, ScanErrorResponse, ScanResponse


router = APIRouter(prefix="/api/v1", tags=["scan"])
_logger = logging.getLogger(__name__)
_MAX_BODY_BYTES = 40 * 1024 * 1024
_IMAGE_SIGNATURES = {"image/jpeg": b"\xff\xd8\xff", "image/png": b"\x89PNG\r\n\x1a\n"}
_FIELDS = {"photo", "barcode_photo", "barcode", "allergens"}
_ALLERGENS = TypeAdapter(list[str])
_REQUEST_BODY = {
    "required": True,
    "content": {
        "multipart/form-data": {
            "schema": {
                "type": "object",
                "required": ["photo", "allergens"],
                "properties": {
                    "photo": {"type": "string", "format": "binary"},
                    "barcode_photo": {"type": "string", "format": "binary"},
                    "barcode": {"type": "string"},
                    "allergens": {"type": "string", "description": "Массив строк JSON, переданный как текст UTF-8"},
                },
            },
            "encoding": {
                "photo": {"contentType": "image/jpeg, image/png"},
                "barcode_photo": {"contentType": "image/jpeg, image/png"},
            },
        },
    },
}


class InvalidScanRequest(Exception):
    def __init__(self, status_code: int, code: str, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.code = code


@dataclass(frozen=True, slots=True)
class ScanInput:
    photo: bytes
    barcode_photo: bytes | None
    barcode: str | None
    allergens: list[str]


def get_reference_repository() -> ReferenceRepository:
    return ReferenceRepository(Path(os.environ.get("SCANBITE_DB_PATH") or DEFAULT_DATABASE))


ScanRepository = Annotated[ReferenceRepository, Depends(get_reference_repository)]


def _malformed() -> InvalidScanRequest:
    return InvalidScanRequest(400, "invalid_multipart", "Некорректное тело multipart/form-data.")


async def _read_body(request: Request) -> bytes:
    body = bytearray()
    try:
        async for chunk in request.stream():
            if len(body) + len(chunk) > _MAX_BODY_BYTES:
                raise InvalidScanRequest(422, "request_too_large", "Размер запроса превышает 40 МиБ.")
            body.extend(chunk)
    except ClientDisconnect as error:
        raise _malformed() from error
    return bytes(body)


def _parse_form(content_type: str, body: bytes) -> ScanInput:
    try:
        form = BytesParser(policy=default).parsebytes(
            b"Content-Type: " + content_type.encode("ascii") + b"\r\n\r\n" + body,
        )
    except (ValueError, RecursionError) as error:
        raise _malformed() from error
    if form.defects or not form.is_multipart():
        raise _malformed()

    parts = {}
    for part in form.iter_parts():
        if part.defects or part.get_content_disposition() != "form-data":
            raise _malformed()
        field = part.get_param("name", header="content-disposition")
        if not isinstance(field, str) or field not in _FIELDS or field in parts:
            raise InvalidScanRequest(422, "invalid_part", "Неизвестная или повторяющаяся часть запроса.")
        if part.is_multipart() or part.get("Content-Transfer-Encoding"):
            raise InvalidScanRequest(422, "invalid_part", f"Некорректный формат части {field}.")
        data = part.get_payload(decode=True)
        if field in ("photo", "barcode_photo"):
            signature = _IMAGE_SIGNATURES.get(part.get_content_type())
            if not part.get_filename() or not signature or not data.startswith(signature):
                raise InvalidScanRequest(422, "invalid_photo", f"Часть {field} должна содержать файл JPEG или PNG.")
        elif part.get_filename() is not None:
            raise InvalidScanRequest(422, "invalid_part", f"Часть {field} должна быть текстовой.")
        parts[field] = data

    if "photo" not in parts or "allergens" not in parts:
        raise InvalidScanRequest(422, "missing_part", "Части photo и allergens обязательны.")
    try:
        allergens = _ALLERGENS.validate_json(parts["allergens"], strict=True)
    except ValidationError as error:
        raise InvalidScanRequest(422, "invalid_allergens", "Часть allergens должна содержать массив строк JSON.") from error

    barcode = None
    if "barcode" in parts:
        try:
            barcode = parts["barcode"].decode("utf-8").strip()
        except UnicodeDecodeError as error:
            raise InvalidScanRequest(422, "invalid_barcode", "Штрихкод должен быть строкой UTF-8.") from error
        if not barcode:
            raise InvalidScanRequest(422, "invalid_barcode", "Переданный штрихкод должен быть непустым.")
    return ScanInput(parts["photo"], parts.get("barcode_photo"), barcode, allergens)


def _error(status_code: int, code: str, message: str, retryable: bool = False) -> JSONResponse:
    error = ScanErrorResponse(
        status="invalid_request" if status_code < 500 else "technical_error",
        error=ErrorDetails(code=code, message=message, retryable=retryable),
    )
    return JSONResponse(error.model_dump(mode="json"), status_code=status_code)


@router.post(
    "/scan",
    response_model=ScanResponse,
    responses={status: {"model": ScanErrorResponse} for status in (400, 415, 422, 500, 503)},
    openapi_extra={"requestBody": _REQUEST_BODY},
)
async def scan(request: Request, repository: ScanRepository) -> ScanResponse | JSONResponse:
    content_type = request.headers.get("content-type", "")
    if content_type.partition(";")[0].strip().lower() != "multipart/form-data":
        return _error(415, "unsupported_media_type", "Ожидается тело multipart/form-data.")

    try:
        form = await run_in_threadpool(_parse_form, content_type, await _read_body(request))
        result, analysis = await run_in_threadpool(
            process_scan, form.photo, form.barcode, form.allergens, repository,
            barcode_photo=form.barcode_photo,
        )
        if result.status == "technical_error":
            if result.error is None:
                raise ValueError("Technical error result without details")
            return _error(503, result.error.code, result.error.message, result.error.retryable)

        return ScanResponse(
            status=result.status,
            catalog_status=result.catalog_status,
            product=ProductResponse.model_validate(result.product, from_attributes=True) if result.product else None,
            message=result.message,
            next_action=result.next_action,
            **analysis,
        )
    except InvalidScanRequest as error:
        return _error(error.status_code, error.code, str(error))
    except InvalidPhoto:
        return _error(422, "invalid_photo", "Не удалось декодировать загруженное фото.")
    except (ReferenceUnavailable, sqlite3.DatabaseError):
        _logger.exception("Reference snapshot unavailable")
        return _error(503, "reference_unavailable", "Справочник состава временно недоступен. Повторите отправку позже.", True)
    except Exception:
        _logger.exception("Scan processing failed")
        return _error(500, "internal_error", "Не удалось завершить анализ продукта.")

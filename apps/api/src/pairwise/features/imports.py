import csv
from collections.abc import Iterator
from hashlib import sha256
from pathlib import Path
from typing import Annotated
from uuid import UUID, uuid4
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile

from defusedxml.common import DefusedXmlException
from fastapi import APIRouter, File, HTTPException, UploadFile
from openpyxl.utils.exceptions import InvalidFileException
from sqlalchemy import delete, insert, select
from sqlalchemy.orm import Session

from pairwise.core.models import ImportBatch, Record, Run
from pairwise.core.settings import settings
from pairwise.features.auth import DB, Identity
from pairwise.features.common import Source, audit, find_run
from pairwise.features.contracts import (
    ConfirmImport,
    ImportInspect,
    ImportView,
    Preview,
    PreviewRow,
    SourceTotals,
)
from pairwise.features.storage import discard, import_view, location
from pairwise.reconciliation.normalization import (
    Mapping,
    Normalized,
    ValidateImport,
    headers_from,
    inspect_sheets,
    normalize_row,
    raw_rows,
    serialize_raw,
    source_rows,
)

router = APIRouter(prefix="/v1", tags=["imports"])
PARSE_ERRORS = (
    BadZipFile,
    InvalidFileException,
    ParseError,
    DefusedXmlException,
    KeyError,
    UnicodeError,
    csv.Error,
    IndexError,
    TypeError,
)
PREVIEW_SIZE = 15


def draft(run: Run) -> None:
    if run.status != "draft":
        raise HTTPException(409, "Inputs are locked. Create a new run to change them.")


def batch_for(db: Session, user: Identity, batch_id: UUID, writable: bool = False):
    batch = db.get(ImportBatch, batch_id)
    if not batch:
        raise HTTPException(404, "Source file not found.")
    run, actor = find_run(db, user, batch.run_id, lock=writable)
    if writable:
        actor.require_owner()
        draft(run)
        db.refresh(batch)
    return batch, run, actor


def raw_path(batch: ImportBatch) -> Path:
    if not batch.storage_key:
        raise HTTPException(409, "The raw file is no longer retained.")
    target = location(batch.storage_key)
    if not target.is_file():
        raise HTTPException(409, "The raw file is unavailable. Upload the source again.")
    return target


def inspect(path: Path, sheet: str | None) -> list[str]:
    try:
        with source_rows(path, sheet) as rows:
            return headers_from(rows)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except PARSE_ERRORS as exc:
        raise HTTPException(422, "The file could not be read as a valid CSV or XLSX.") from exc


def normalized_rows(path: Path, mapping: Mapping, run: Run) -> Iterator[Normalized]:
    try:
        with source_rows(path, mapping.sheet) as rows:
            headers = headers_from(rows)
            if not mapping.columns() <= set(headers):
                raise ValueError("One or more mapped headers are missing from the worksheet.")
            for number, raw in raw_rows(rows, headers, settings.upload_rows):
                yield normalize_row(number, raw, mapping, run.currency, run.from_date, run.to_date)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except PARSE_ERRORS as exc:
        raise HTTPException(422, "The source contains malformed CSV or XLSX data.") from exc


def write_upload(file: UploadFile, suffix: str) -> tuple[str, int, str, list[str]]:
    storage_key = f"{uuid4().hex}{suffix}"
    path = location(storage_key)
    path.parent.mkdir(parents=True, exist_ok=True)
    fingerprint = sha256()
    size = 0
    try:
        with path.open("xb") as target:
            while chunk := file.file.read(1024 * 1024):
                size += len(chunk)
                if size > settings.upload_bytes:
                    raise HTTPException(413, "The source file exceeds the upload size limit.")
                fingerprint.update(chunk)
                target.write(chunk)
        sheets = inspect_sheets(path) if suffix == ".xlsx" else []
        if suffix == ".xlsx" and not sheets:
            raise ValueError("The spreadsheet has no worksheets.")
        if suffix == ".csv":
            inspect(path, None)
    except PARSE_ERRORS as exc:
        discard(storage_key)
        raise HTTPException(422, "Upload a readable CSV or XLSX file.") from exc
    except ValueError as exc:
        discard(storage_key)
        raise HTTPException(422, str(exc)) from exc
    except BaseException:
        discard(storage_key)
        raise
    return storage_key, size, fingerprint.hexdigest(), sheets


@router.post("/runs/{run_id}/imports/{source}", response_model=ImportView)
def upload(
    run_id: UUID, source: Source, file: Annotated[UploadFile, File()], db: DB, user: Identity
) -> ImportView:
    run, actor = find_run(db, user, run_id, lock=True)
    actor.require_owner()
    draft(run)
    name = (file.filename or "").replace("\\", "/").rsplit("/", 1)[-1]
    suffix = Path(name).suffix.lower()
    if suffix not in {".csv", ".xlsx"} or len(name) > 255:
        raise HTTPException(415, "Choose a CSV or XLSX file with a valid filename.")
    key, size, fingerprint, sheets = write_upload(file, suffix)
    old_key = None
    try:
        existing = db.scalar(
            select(ImportBatch).where(
                ImportBatch.run_id == run.id,
                ImportBatch.source == source,
            )
        )
        if existing and existing.sha256 == fingerprint and existing.storage_key:
            if location(existing.storage_key).is_file():
                discard(key)
                return import_view(existing, duplicate=True)
        if existing and existing.sha256 == fingerprint:
            existing.storage_key = key
            audit(
                db,
                run,
                "source_uploaded",
                actor=actor.user_id,
                entity=existing.id,
                after={"source": source, "sha256": fingerprint, "restored": True},
            )
            db.commit()
            return import_view(existing, duplicate=True)
        duplicate = (
            db.scalar(
                select(ImportBatch.id).where(
                    ImportBatch.run_id == run.id,
                    ImportBatch.sha256 == fingerprint,
                )
            )
            is not None
        )
        if existing:
            old_key = existing.storage_key
            db.delete(existing)
            db.flush()
        batch = ImportBatch(
            run_id=run.id,
            source=source,
            filename=name,
            size=size,
            sha256=fingerprint,
            storage_key=key,
            sheets=sheets,
        )
        db.add(batch)
        db.flush()
        audit(
            db,
            run,
            "source_uploaded",
            actor=actor.user_id,
            entity=batch.id,
            after={"source": source, "sha256": fingerprint, "replaced": existing is not None},
        )
        db.commit()
    except BaseException:
        discard(key)
        raise
    discard(old_key)
    return import_view(batch, duplicate)


@router.delete("/imports/{batch_id}", status_code=204)
def remove(batch_id: UUID, db: DB, user: Identity) -> None:
    batch, run, actor = batch_for(db, user, batch_id, writable=True)
    audit(
        db,
        run,
        "source_removed",
        actor=actor.user_id,
        entity=batch.id,
        before={"source": batch.source, "sha256": batch.sha256},
    )
    db.delete(batch)
    db.commit()
    discard(batch.storage_key)


@router.get("/imports/{batch_id}/columns", response_model=ImportInspect)
def columns(batch_id: UUID, db: DB, user: Identity, sheet: str | None = None) -> ImportInspect:
    batch, _, actor = batch_for(db, user, batch_id)
    actor.require_owner()
    return ImportInspect(headers=inspect(raw_path(batch), sheet))


def preview_row(row: Normalized) -> PreviewRow:
    return PreviewRow(
        row_number=row.row_number,
        raw=serialize_raw(row.raw),
        transaction_date=row.transaction_date,
        amount=row.amount,
        direction=row.direction,
        reference=row.reference,
        description=row.description,
        exclusion=row.exclusion,
    )


@router.put("/imports/{batch_id}/mapping", response_model=Preview)
def validate(batch_id: UUID, data: ValidateImport, db: DB, user: Identity) -> Preview:
    batch, run, actor = batch_for(db, user, batch_id, writable=True)
    mapping = data.mapping.model_dump()
    totals = SourceTotals()
    result = Preview(rows=[], issues=[], valid=0, invalid=0, outside_range=0, totals=totals)
    for row in normalized_rows(raw_path(batch), data.mapping, run):
        if len(result.rows) < PREVIEW_SIZE:
            result.rows.append(preview_row(row))
        if row.filtered:
            result.outside_range += 1
        elif row.exclusion:
            result.invalid += 1
            if (data.page - 1) * PREVIEW_SIZE < result.invalid <= data.page * PREVIEW_SIZE:
                result.issues.append(preview_row(row))
        elif row.amount is not None:
            result.valid += 1
            if row.direction == "inflow":
                totals.inflow += row.amount
            else:
                totals.outflow += row.amount
    totals.eligible = result.valid
    totals.excluded = result.invalid + result.outside_range
    if batch.mapping != mapping:
        before = {"mapping": batch.mapping}
        batch.mapping = mapping
        batch.confirmed = False
        db.execute(delete(Record).where(Record.import_id == batch.id))
        audit(
            db,
            run,
            "mapping_validated",
            actor=actor.user_id,
            entity=batch.id,
            before=before,
            after={"mapping": mapping, "valid": result.valid, "invalid": result.invalid},
        )
        db.commit()
    return result


def record_values(row: Normalized, batch: ImportBatch, run: Run) -> dict:
    return dict(
        run_id=run.id,
        import_id=batch.id,
        source=batch.source,
        row_number=row.row_number,
        raw=serialize_raw(row.raw),
        transaction_date=row.transaction_date,
        amount=row.amount,
        direction=row.direction,
        currency=run.currency,
        reference=row.reference,
        description=row.description,
        normalized_reference=row.normalized_reference,
        normalized_description=row.normalized_description,
        status="excluded" if row.exclusion else "unmatched",
        exclusion=row.exclusion,
        flags=[],
    )


@router.post("/imports/{batch_id}/confirm", response_model=ImportView)
def confirm(batch_id: UUID, data: ConfirmImport, db: DB, user: Identity) -> ImportView:
    batch, run, actor = batch_for(db, user, batch_id, writable=True)
    if batch.confirmed:
        return import_view(batch)
    if not batch.mapping:
        raise HTTPException(409, "Validate the column mapping before confirming the source.")
    mapping = Mapping.model_validate(batch.mapping)
    counts = {"eligible": 0, "invalid": 0, "outside_range": 0}
    values: list[dict] = []
    for row in normalized_rows(raw_path(batch), mapping, run):
        if row.filtered:
            counts["outside_range"] += 1
        elif row.exclusion:
            counts["invalid"] += 1
            if not data.exclude_invalid:
                raise HTTPException(422, "Correct invalid rows or explicitly exclude them.")
        else:
            counts["eligible"] += 1
        values.append(record_values(row, batch, run))
        if len(values) == 500:
            db.execute(insert(Record), values)
            values.clear()
    if not counts["eligible"]:
        raise HTTPException(422, "This source must have at least one eligible record.")
    if values:
        db.execute(insert(Record), values)
    batch.confirmed = True
    audit(db, run, "source_confirmed", actor=actor.user_id, entity=batch.id, after=counts)
    db.commit()
    return import_view(batch)

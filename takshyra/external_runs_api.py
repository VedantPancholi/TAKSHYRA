"""Authenticated registration and immutable terminal reports with bounded input."""

import json
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import ValidationError
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from takshyra.auth import Identity, executor, identity
from takshyra.db import session
from takshyra.external_runs import (
    PipelineRegistration, RunReport, get_pipeline, ingest, observation_view, pipeline_view, register,
)
from takshyra.models import ExternalRunObservation as Observation

router = APIRouter(prefix="/api/v1", tags=["External pipelines"])


async def bounded_json(request: Request, model):
    if request.headers.get("content-type", "").split(";")[0].strip() != "application/json":
        raise HTTPException(415, "JSON required")
    if request.headers.get("content-encoding", "identity") != "identity":
        raise HTTPException(415, "Compressed reports are not accepted")
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > 8192:
            raise HTTPException(413, "Report exceeds 8192 bytes")
        body.extend(chunk)
    try:
        return model.model_validate(json.loads(body, object_pairs_hook=unique_keys))
    except (ValidationError, ValueError, UnicodeDecodeError, RecursionError):
        # Never echo submitted logs, credentials or unknown input values.
        raise HTTPException(422, "Invalid reporting payload; see the external pipeline contract") from None


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key")
        result[key] = value
    return result


async def registration_body(request: Request) -> PipelineRegistration:
    return await bounded_json(request, PipelineRegistration)


async def report_body(request: Request) -> RunReport:
    return await bounded_json(request, RunReport)


def request_schema(model):
    return {"requestBody": {"required": True, "content": {
        "application/json": {"schema": model.model_json_schema()},
    }}}


@router.post("/pipelines", openapi_extra=request_schema(PipelineRegistration))
def register_pipeline(response: Response, principal: Identity = Depends(executor),
                      body: PipelineRegistration = Depends(registration_body),
                      db: Session = Depends(session)):
    row, created = register(db, principal, body)
    db.commit()
    response.status_code = 201 if created else 200
    return {**pipeline_view(row), "created": created}


@router.get("/pipelines/{pipeline_id}")
def pipeline_detail(pipeline_id: UUID, principal: Identity = Depends(identity),
                    db: Session = Depends(session)):
    return pipeline_view(get_pipeline(db, principal.tenant_id, str(pipeline_id)))


@router.post("/pipelines/{pipeline_id}/observations", openapi_extra=request_schema(RunReport))
def report_run(pipeline_id: UUID, response: Response, principal: Identity = Depends(executor),
               body: RunReport = Depends(report_body), db: Session = Depends(session)):
    row, created = ingest(db, principal, str(pipeline_id), body)
    db.commit()
    response.status_code = 201 if created else 200
    return {**observation_view(row), "created": created}


@router.get("/pipelines/{pipeline_id}/observations")
def history(pipeline_id: UUID, limit: int = Query(25, ge=1, le=100), before: UUID | None = None,
            principal: Identity = Depends(identity), db: Session = Depends(session)):
    get_pipeline(db, principal.tenant_id, str(pipeline_id))
    scope = (Observation.tenant_id == principal.tenant_id,
             Observation.pipeline_id == str(pipeline_id))
    query = select(Observation).where(*scope)
    if before:
        anchor = db.scalar(select(Observation).where(*scope, Observation.id == str(before)))
        if not anchor:
            raise HTTPException(404, "History cursor not found")
        query = query.where(or_(Observation.received_at < anchor.received_at, and_(
            Observation.received_at == anchor.received_at, Observation.id < anchor.id,
        )))
    rows = db.scalars(query.order_by(Observation.received_at.desc(), Observation.id.desc())
                      .limit(limit + 1)).all()
    return {"items": [observation_view(row) for row in rows[:limit]],
            "next_cursor": rows[limit - 1].id if len(rows) > limit else None}

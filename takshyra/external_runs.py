"""Metadata reporting contract. This module never runs the reporting pipeline."""

import hashlib
import json
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import HTTPException
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from takshyra.auth import Identity
from takshyra.incidents import record_observation
from takshyra.models import AuditEvent, ExternalRunObservation, Pipeline, now


class PipelineRegistration(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=64, pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_.-]*$")


class RunReport(BaseModel):
    model_config = ConfigDict(extra="forbid")
    external_run_id: str = Field(min_length=1, max_length=128,
                                 pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_.:-]*$")
    execution_status: Literal["SUCCEEDED", "FAILED", "CANCELLED"]
    quality_status: Literal["PASS", "FAIL", "UNKNOWN"]
    started_at: AwareDatetime
    finished_at: AwareDatetime
    rows_written: int | None = Field(default=None, ge=0, le=2147483647, strict=True)

    @field_validator("started_at", "finished_at", mode="before")
    @classmethod
    def timestamp_type(cls, value):
        if not isinstance(value, (str, datetime)):
            raise ValueError("Use an ISO 8601 timestamp with timezone")
        if isinstance(value, str) and "T" not in value.upper():
            raise ValueError("Use an ISO 8601 timestamp with timezone")
        return value

    @model_validator(mode="after")
    def consistent(self):
        try:
            self.started_at = self.started_at.astimezone(timezone.utc)
            self.finished_at = self.finished_at.astimezone(timezone.utc)
        except OverflowError:
            raise ValueError("Timestamp is outside the supported UTC range") from None
        if self.finished_at < self.started_at:
            raise ValueError("finish precedes start")
        if self.finished_at > now() + timedelta(minutes=5):
            raise ValueError("finish is in the future")
        if self.execution_status != "SUCCEEDED" and self.quality_status != "UNKNOWN":
            raise ValueError("incomplete execution requires unknown quality")
        return self


def insert_for(db: Session, model):
    dialect = db.get_bind().dialect.name
    if dialect not in {"postgresql", "sqlite"}:
        raise RuntimeError("Reporting requires PostgreSQL or SQLite")
    return (pg_insert if dialect == "postgresql" else sqlite_insert)(model)


def register(db: Session, principal: Identity, body: PipelineRegistration) -> tuple[Pipeline, bool]:
    inserted = db.scalar(insert_for(db, Pipeline).values(
        tenant_id=principal.tenant_id, name=body.name, source_kind="external_v1",
    ).on_conflict_do_nothing(index_elements=[Pipeline.tenant_id, Pipeline.name]).returning(Pipeline.id))
    pipeline = db.scalar(select(Pipeline).where(
        Pipeline.tenant_id == principal.tenant_id, Pipeline.name == body.name,
    ))
    if pipeline.source_kind != "external_v1":
        raise HTTPException(409, "That pipeline name is already used by another integration")
    if inserted:
        db.add(AuditEvent(tenant_id=principal.tenant_id, actor_id=principal.user_id,
                          action="EXTERNAL_PIPELINE_REGISTER", target_id=pipeline.id, outcome="CREATED"))
    return pipeline, bool(inserted)


def get_pipeline(db: Session, tenant_id: str, pipeline_id: str) -> Pipeline:
    pipeline = db.scalar(select(Pipeline).where(
        Pipeline.tenant_id == tenant_id, Pipeline.id == pipeline_id,
    ))
    if not pipeline:
        raise HTTPException(404, "Pipeline not found")
    return pipeline


def ingest(db: Session, principal: Identity, pipeline_id: str,
           body: RunReport) -> tuple[ExternalRunObservation, bool]:
    pipeline = get_pipeline(db, principal.tenant_id, pipeline_id)
    if pipeline.source_kind != "external_v1":
        raise HTTPException(422, "Register an external pipeline before reporting runs")
    digest = hashlib.sha256(json.dumps({"version": 1, "report": body.model_dump(mode="json")}, sort_keys=True,
                                      separators=(",", ":")).encode()).hexdigest()
    # The unique insert serializes competing reporters in PostgreSQL. The winner's
    # observation, incident and audit commit together; a replay creates no effects.
    inserted = db.scalar(insert_for(db, ExternalRunObservation).values(
        tenant_id=principal.tenant_id, pipeline_id=pipeline_id, payload_digest=digest,
        **body.model_dump(),
    ).on_conflict_do_nothing(index_elements=[
        ExternalRunObservation.tenant_id, ExternalRunObservation.pipeline_id,
        ExternalRunObservation.external_run_id,
    ]).returning(ExternalRunObservation.id))
    observation = db.scalar(select(ExternalRunObservation).where(
        ExternalRunObservation.tenant_id == principal.tenant_id,
        ExternalRunObservation.pipeline_id == pipeline_id,
        ExternalRunObservation.external_run_id == body.external_run_id,
    ))
    if observation.payload_digest != digest:
        raise HTTPException(409, "Run ID already has a different terminal report")
    if not inserted:
        return observation, False
    code = ("EXTERNAL_EXECUTION_FAILED" if body.execution_status == "FAILED" else
            "EXTERNAL_QUALITY_FAILED" if body.quality_status == "FAIL" else None)
    if code:
        incident = record_observation(
            db, tenant_id=principal.tenant_id, pipeline_id=pipeline_id,
            category="EXECUTION_FAILURE" if body.execution_status == "FAILED" else "QUALITY_FAILURE",
            severity="HIGH", error_code=code, source_kind="EXTERNAL_RUN", source_id=observation.id,
            provenance="reported",
        )
        observation.incident_id = incident.id
    db.add(AuditEvent(tenant_id=principal.tenant_id, actor_id=principal.user_id,
                      action="EXTERNAL_RUN_REPORT", target_id=observation.id, outcome="RECORDED"))
    return observation, True


def utc(value: datetime) -> str:
    return value.replace(tzinfo=timezone.utc).isoformat() if value.tzinfo is None else value.isoformat()


def pipeline_view(row: Pipeline) -> dict:
    return {"id": row.id, "name": row.name, "source_kind": row.source_kind}


def observation_view(row: ExternalRunObservation) -> dict:
    return {
        "id": row.id, "pipeline_id": row.pipeline_id, "external_run_id": row.external_run_id,
        "execution_status": row.execution_status, "quality_status": row.quality_status,
        "started_at": utc(row.started_at), "finished_at": utc(row.finished_at),
        "received_at": utc(row.received_at), "rows_written": row.rows_written,
        "incident_id": row.incident_id, "provenance": "reported",
    }

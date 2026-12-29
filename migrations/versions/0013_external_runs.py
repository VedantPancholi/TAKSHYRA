"""Immutable, tenant-bound reports from external pipelines."""

from alembic import op
import sqlalchemy as sa

revision = "0013_external_runs"
down_revision = "0012_broker_stream"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "external_run_observations",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("pipeline_id", sa.String(36), nullable=False),
        sa.Column("external_run_id", sa.String(128), nullable=False),
        sa.Column("payload_digest", sa.String(64), nullable=False),
        sa.Column("execution_status", sa.String(16), nullable=False),
        sa.Column("quality_status", sa.String(16), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("rows_written", sa.Integer()),
        sa.Column("incident_id", sa.String(36)),
        sa.ForeignKeyConstraint(["tenant_id", "pipeline_id"], ["pipelines.tenant_id", "pipelines.id"]),
        sa.ForeignKeyConstraint(["tenant_id", "incident_id"], ["incidents.tenant_id", "incidents.id"]),
        sa.UniqueConstraint("tenant_id", "pipeline_id", "external_run_id"),
    )
    op.create_index("ix_external_runs_history", "external_run_observations",
                    ["tenant_id", "pipeline_id", "received_at", "id"])


def downgrade() -> None:
    op.drop_index("ix_external_runs_history", table_name="external_run_observations")
    op.drop_table("external_run_observations")

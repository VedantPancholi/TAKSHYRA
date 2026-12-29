FROM python:3.13-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY pyproject.toml ./
COPY takshyra ./takshyra
RUN pip install --no-cache-dir .
COPY alembic.ini ./
COPY migrations ./migrations
COPY seed ./seed
COPY scripts/smoke.py ./scripts/smoke.py
COPY scripts/smoke_m2.py ./scripts/smoke_m2.py
COPY scripts/smoke_m3.py ./scripts/smoke_m3.py
COPY scripts/smoke_m4.py ./scripts/smoke_m4.py
COPY scripts/smoke_m5.py ./scripts/smoke_m5.py
COPY scripts/smoke_m6.py ./scripts/smoke_m6.py
COPY scripts/smoke_m8.py ./scripts/smoke_m8.py
COPY scripts/smoke_m9.py ./scripts/smoke_m9.py
COPY scripts/smoke_m9_adf.py ./scripts/smoke_m9_adf.py
COPY scripts/smoke_m9_adf_faults.py ./scripts/smoke_m9_adf_faults.py
COPY scripts/smoke_m9_broker.py ./scripts/smoke_m9_broker.py
COPY scripts/adf_ingest.py ./scripts/adf_ingest.py
COPY scripts/smoke_external.py ./scripts/smoke_external.py
COPY examples/external_csv ./examples/external_csv
EXPOSE 8000

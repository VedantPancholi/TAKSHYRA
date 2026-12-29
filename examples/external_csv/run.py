"""Run an ordinary CSV job, persist its result, then report metadata to TAKSHYRA."""

import argparse
import csv
import json
import os
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from uuid import uuid4

from takshyra.client import ReportingClient, ReportingError


def transform(source: Path, destination: Path) -> tuple[int, bool]:
    totals: dict[str, Decimal] = {}
    valid = True
    count = 0
    with source.open(newline="", encoding="utf-8") as stream:
        rows = csv.DictReader(stream)
        if rows.fieldnames != ["customer", "amount"]:
            raise ValueError("Expected customer and amount columns")
        for row in rows:
            customer = row["customer"]
            amount = Decimal(row["amount"])
            if not amount.is_finite():
                raise ValueError("Non-finite amount")
            count += 1
            valid = valid and bool(customer.strip()) and amount >= 0
            totals[customer] = totals.get(customer, Decimal(0)) + amount
    with destination.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(["customer", "total_amount"])
        writer.writerows(sorted(totals.items()))
    return len(totals), valid and count > 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=Path(__file__).with_name("orders.csv"))
    parser.add_argument("--output", type=Path, default=Path("outputs/external-csv"))
    parser.add_argument("--name", default="customer_totals")
    parser.add_argument("--replay", type=Path, help="Deliver an existing report without running the job")
    args = parser.parse_args()
    if args.replay:
        report = json.loads(args.replay.read_text(encoding="utf-8"))
        report_path = args.replay
    else:
        run_id = str(uuid4())
        folder = args.output / run_id
        folder.mkdir(parents=True, exist_ok=False)
        started = datetime.now(timezone.utc).isoformat()
        try:
            rows, valid = transform(args.input, folder / "customer_totals.csv")
            execution, quality = "SUCCEEDED", "PASS" if valid else "FAIL"
        except (OSError, ValueError, InvalidOperation, TypeError, csv.Error):
            rows, execution, quality = None, "FAILED", "UNKNOWN"
        report = {
            "external_run_id": run_id, "started_at": started,
            "finished_at": datetime.now(timezone.utc).isoformat(),
            "execution_status": execution, "quality_status": quality, "rows_written": rows,
        }
        report_path = folder / "report.json"
        report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"Report saved: {report_path}")
    print(f"Execution: {report['execution_status']}; quality: {report['quality_status']}")
    try:
        client = ReportingClient(
            os.environ.get("TAKSHYRA_URL", "http://127.0.0.1:8000"),
            tenant=os.environ.get("TAKSHYRA_TENANT", "demo-a"),
            username=os.environ.get("TAKSHYRA_USERNAME", "demo-a-executor"),
            password=os.environ["TAKSHYRA_PASSWORD"],
        )
        pipeline = client.register(args.name)
        result = client.report(pipeline["id"], report)
    except (KeyError, ValueError, ReportingError) as exc:
        print("Report delivery needs attention; the completed job has not been rerun.")
        if isinstance(exc, ReportingError):
            print(str(exc))
        print("Set TAKSHYRA_PASSWORD and replay this file with --replay and the same --name.")
        return 2
    print(f"Pipeline: {pipeline['id']}; observation: {result['id']}; created: {result['created']}")
    if result["incident_id"]:
        print(f"Incident: {result['incident_id']}")
    return 0 if report["execution_status"] == "SUCCEEDED" and report["quality_status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())

"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { api, Incident, Pipeline, Pill, Session, stamp, useWorkspace } from "../../workspace-context";

type Observation = {
  id: string; external_run_id: string; execution_status: string; quality_status: string;
  started_at: string; finished_at: string; received_at: string;
  rows_written: number | null; incident_id: string | null;
};
type History = { items: Observation[]; next_cursor: string | null };

export default function PipelinePage() {
  const { id } = useParams<{ id: string }>();
  const { session } = useWorkspace();
  return session ? <PipelineDetail key={`${session.tenant}:${session.username}:${id}`} id={id} session={session} /> : null;
}

function PipelineDetail({ id, session }: { id: string; session: Session }) {
  const router = useRouter();
  const { selectIncident, perform } = useWorkspace();
  const [pipeline, setPipeline] = useState<Pipeline | null>(null);
  const [history, setHistory] = useState<History>({ items: [], next_cursor: null });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [refresh, setRefresh] = useState(0);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError("");
    Promise.all([
      api<Pipeline>(session, "GET", `pipelines/${id}`),
      api<History>(session, "GET", `pipelines/${id}/observations?limit=25`),
    ]).then(([item, runs]) => {
      if (active) { setPipeline(item); setHistory(runs); }
    }).catch((cause) => {
      if (active) setError(cause instanceof Error ? cause.message : "Could not load pipeline");
    }).finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [id, session, refresh]);

  async function loadOlder() {
    if (!history.next_cursor) return;
    setLoading(true);
    setError("");
    try {
      const page = await api<History>(session, "GET", `pipelines/${id}/observations?limit=25&before=${history.next_cursor}`);
      setHistory((current) => ({ items: [...current.items, ...page.items], next_cursor: page.next_cursor }));
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not load older reports");
    } finally { setLoading(false); }
  }

  async function openIncident(incidentId: string) {
    await perform(async () => {
      const incident = await api<Incident>(session, "GET", `incidents/${incidentId}`);
      await selectIncident(session, incident);
      router.push("/incidents");
    });
  }

  return <>
    <Link className="pipeline-link" href="/pipelines">← All pipelines</Link>
    <div className="page-heading">
      <div><div className="eyebrow">WORKSPACE / PIPELINE DETAIL</div><h1>{pipeline?.name ?? "Pipeline"}</h1><p className="mono pipeline-id">{id}</p></div>
      <button className="outline" disabled={loading} onClick={() => setRefresh((value) => value + 1)}>Refresh history</button>
    </div>
    {error && <div className="scope-banner" role="alert">{error} Use Refresh history to retry.</div>}
    {pipeline?.source_kind === "external_v1" ? <>
      <div className="scope-banner"><strong>Reported by your pipeline</strong><span>These outcomes are supplied by the reporting job. TAKSHYRA has not independently verified the data or repaired the pipeline. A successful later run does not close an earlier incident.</span></div>
      <details className="panel integration-guide" open={!loading && history.items.length === 0}>
        <summary>Connect your Python job</summary>
        <p>Use the development reporting client from this repository. Supply credentials through environment variables. Each attempt needs a unique, stable run ID; retry delivery using the exact same report.</p>
        <pre><code>{`from takshyra.client import ReportingClient
import os

client = ReportingClient(
    os.environ["TAKSHYRA_URL"],
    tenant=os.environ["TAKSHYRA_TENANT"],
    username=os.environ["TAKSHYRA_USERNAME"],
    password=os.environ["TAKSHYRA_PASSWORD"],
)
client.report("${id}", report)`}</code></pre>
        <p>Build <code>report</code> from your job&apos;s terminal result: <code>external_run_id</code>, <code>execution_status</code>, <code>quality_status</code>, timezone-aware <code>started_at</code> and <code>finished_at</code>, and optional <code>rows_written</code>.</p>
        <p className="muted">For a working CSV example and delivery retries, see <code>docs/49_EXTERNAL_PIPELINES.md</code> in the repository. Development authentication is intended for local evaluation.</p>
      </details>
      <section className="panel run-history" aria-label="External run history" aria-busy={loading}>
        <div className="panel-heading"><strong>Run history</strong><span>{history.items.length} loaded · newest received first</span></div>
        {history.items.map((run) => <article className="run-report" key={run.id}>
          <div className="run-report-heading"><h2 className="mono">{run.external_run_id}</h2>{run.incident_id && <button className="outline" onClick={() => openIncident(run.incident_id!)}>View incident →</button>}</div>
          <dl className="run-report-facts">
            <div><dt>Execution</dt><dd><Pill value={run.execution_status} /></dd></div>
            <div><dt>Quality</dt><dd><Pill value={run.quality_status} /></dd></div>
            <div><dt>Rows written</dt><dd>{run.rows_written ?? "Not reported"}</dd></div>
            <div><dt>Started</dt><dd>{stamp(run.started_at)}</dd></div>
            <div><dt>Finished</dt><dd>{stamp(run.finished_at)}</dd></div>
            <div><dt>Received</dt><dd>{stamp(run.received_at)}</dd></div>
          </dl>
        </article>)}
        {!history.items.length && !loading && !error && <div className="empty">No reports received. Run the CSV example or connect your job, then refresh this history.</div>}
        {loading && <p className="empty" role="status">Loading reports…</p>}
        {history.next_cursor && <div className="history-more"><button className="outline" disabled={loading} onClick={loadOlder}>Load older reports</button></div>}
      </section>
    </> : pipeline && <div className="scope-banner"><strong>{pipeline.source_kind.replaceAll("_", " ")}</strong><span>This integration uses its own execution workflow. External report history is available for pipelines registered with the reporting client.</span><Link href="/incidents">View incidents →</Link></div>}
  </>;
}

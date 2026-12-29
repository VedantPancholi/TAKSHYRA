"use client";

import Link from "next/link";
import { FormEvent, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { api, Pipeline, Pill, useWorkspace } from "../workspace-context";

export default function PipelinesPage() {
  const router = useRouter();
  const { session, pipelines, setPipelines, demoPipeline, incidents, canExecute, busy, perform,
    setNotice, createRowDeficit, selectIncident } = useWorkspace();
  const [name, setName] = useState("");
  const activeSession = useRef(session);
  useEffect(() => {
    activeSession.current = session;
    return () => { activeSession.current = null; };
  }, [session]);
  async function register(event: FormEvent) {
    event.preventDefault();
    if (!session) return;
    await perform(async () => {
      const pipeline = await api<Pipeline>(session, "POST", "pipelines", { name });
      if (activeSession.current !== session) return;
      const list = await api<{ items: Pipeline[] }>(session, "GET", "pipelines");
      if (activeSession.current !== session) return;
      setPipelines(list.items);
      setNotice("Pipeline registered. Connect your job to start reporting runs.");
      router.push(`/pipelines/${pipeline.id}`);
    });
  }
  if (!session) return null;

  return <>
    <div className="page-heading">
      <div><div className="eyebrow">WORKSPACE / PIPELINES</div><h1>Pipelines</h1><p>Registered pipelines and the incidents linked to their runs.</p></div>
      {canExecute && <button className="outline" disabled={busy || !demoPipeline} onClick={() => createRowDeficit(session)}>+ Create local row deficit run</button>}
    </div>
    <div className="scope-banner"><strong>Connect an existing job</strong><span>Report execution and quality from Python, a scheduler, or a cloud job. External reports are metadata supplied by your job; automated cloud repairs are not enabled.</span></div>
    {canExecute && <form className="panel register-pipeline" onSubmit={register}>
      <div><h2>Register an external pipeline</h2><p className="muted" id="pipeline-name-help">Use a stable name: letters, numbers, dots, underscores or hyphens. The same name returns the same pipeline.</p></div>
      <label>Pipeline name<input required maxLength={64} pattern="[a-zA-Z0-9][a-zA-Z0-9_.\-]*" aria-describedby="pipeline-name-help" value={name} placeholder="customer_totals" onChange={(event) => setName(event.target.value)} /></label>
      <button className="primary" disabled={busy}>Register pipeline</button>
    </form>}
    <section className="pipeline-grid" aria-label="Registered pipelines">
      {pipelines.length ? pipelines.map((pipeline) => {
        const linked = incidents.filter((item) => item.pipeline_id === pipeline.id);
        const unresolved = linked.filter((item) => item.status !== "RESOLVED");
        return <article className="panel pipeline-card" key={pipeline.id}>
          <div className="pipeline-card-top"><span className="eyebrow">REGISTERED PIPELINE</span><Pill value={unresolved.length ? "OPEN" : "NO ACTIVE INCIDENTS"} /></div>
          <h2><Link href={`/pipelines/${pipeline.id}`}>{pipeline.name}</Link></h2>
          <p className="muted">{pipeline.source_kind.replaceAll("_", " ")}</p>
          <p className="mono muted">{pipeline.id}</p>
          <div className="pipeline-facts"><div><span>LINKED INCIDENTS</span><strong>{linked.length}</strong></div><div><span>UNRESOLVED</span><strong>{unresolved.length}</strong></div></div>
          <div className="pipeline-recent"><h3>Recent signals</h3>
            {linked.length ? linked.slice(0, 3).map((incident) => <button key={incident.id} type="button" onClick={() => { selectIncident(session, incident); router.push("/incidents"); }}>
              <span>{incident.error_code}</span><Pill value={incident.status} /><span aria-hidden="true">→</span>
            </button>) : <p className="muted">No linked incidents in this tenant.</p>}
          </div>
          <Link className="pipeline-link" href={`/pipelines/${pipeline.id}`}>View pipeline →</Link>
        </article>;
      }) : <div className="panel empty">No pipelines are registered for this tenant.</div>}
    </section>
  </>;
}

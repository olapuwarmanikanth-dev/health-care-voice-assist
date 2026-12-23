import { useState } from "react";
import { patch, post, qs, request } from "../api/client";
import type { Appointment, EscalationItem, ReceptionMetrics, Slot } from "../api/types";
import { Empty, ErrorState, Loading } from "../components/States";
import { useAsync } from "../hooks/useAsync";

type Tab = "overview" | "escalations" | "appointments" | "slots";
const TABS: { id: Tab; label: string }[] = [
  { id: "overview", label: "Overview" },
  { id: "escalations", label: "Escalations" },
  { id: "appointments", label: "Appointment requests" },
  { id: "slots", label: "Slots" },
];
const DEPARTMENTS = ["gp", "nurse", "blood_test", "pharmacist"];

const when = (iso: string) =>
  new Date(iso).toLocaleString("en-GB", { weekday: "short", day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" });
const pct = (v: number | null) => (v === null ? "no data yet" : `${Math.round(v * 100)}%`);

export function ReceptionDeskPage() {
  const [tab, setTab] = useState<Tab>("overview");
  return (
    <section className="page">
      <h1>Reception desk</h1>
      <div className="tabs" role="tablist">
        {TABS.map((t) => (
          <button key={t.id} type="button" role="tab" aria-selected={tab === t.id} className={`btn ${tab === t.id ? "btn-primary" : ""}`} onClick={() => setTab(t.id)}>
            {t.label}
          </button>
        ))}
      </div>
      {tab === "overview" && <Overview />}
      {tab === "escalations" && <Escalations />}
      {tab === "appointments" && <Appointments />}
      {tab === "slots" && <Slots />}
    </section>
  );
}

function Counts({ title, data }: { title: string; data: Record<string, number> }) {
  const entries = Object.entries(data).sort((a, b) => b[1] - a[1]);
  return (
    <div className="card">
      <h2>{title}</h2>
      {entries.length === 0 ? (
        <p className="muted">No data yet.</p>
      ) : (
        <table className="table">
          <tbody>
            {entries.map(([k, v]) => (
              <tr key={k}>
                <td>{k.replace(/_/g, " ")}</td>
                <td>{v}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}

function Overview() {
  const [days, setDays] = useState(30);
  const m = useAsync(() => request<ReceptionMetrics>(`/api/v1/reception/metrics${qs({ days })}`), [days]);
  if (m.loading && !m.data) return <Loading />;
  if (m.error) return <ErrorState message={m.error} onRetry={m.reload} />;
  const d = m.data!;
  return (
    <>
      <p className="muted">
        Counted from stored events in the last{" "}
        <select value={days} onChange={(e) => setDays(Number(e.target.value))} aria-label="Period">
          {[1, 7, 30, 90].map((n) => (
            <option key={n} value={n}>
              {n} day{n > 1 ? "s" : ""}
            </option>
          ))}
        </select>
        . Message text is not stored in these events.
      </p>
      <div className="stats">
        <div className="stat"><span className="stat-value">{d.messages}</span><span className="stat-label">messages</span></div>
        <div className="stat"><span className="stat-value">{d.conversations}</span><span className="stat-label">conversations</span></div>
        <div className="stat"><span className="stat-value">{pct(d.handover_rate)}</span><span className="stat-label">handed to staff</span></div>
        <div className="stat"><span className="stat-value">{pct(d.answered_from_documents_rate)}</span><span className="stat-label">answered from documents</span></div>
        <div className="stat"><span className="stat-value">{pct(d.clarification_rate)}</span><span className="stat-label">needed clarification</span></div>
        <div className="stat"><span className="stat-value">{d.avg_latency_ms === null ? "no data yet" : `${d.avg_latency_ms} ms`}</span><span className="stat-label">average reply time</span></div>
      </div>
      <div className="grid-2">
        <Counts title="Open escalations by priority" data={d.open_escalations_by_priority} />
        <Counts title="Safety outcomes" data={d.by_safety_level} />
        <Counts title="Intents" data={d.by_intent} />
        <Counts title="Appointments by status" data={d.appointments_by_status} />
        <Counts title="Channel (text or voice)" data={d.by_channel} />
        <Counts title="Outcomes" data={d.by_outcome} />
      </div>
    </>
  );
}

function Escalations() {
  const [status, setStatus] = useState("open");
  const list = useAsync(() => request<EscalationItem[]>(`/api/v1/reception/escalations${qs({ status })}`), [status]);
  const [notes, setNotes] = useState<Record<number, string>>({});
  const [error, setError] = useState<string | null>(null);

  async function update(e: EscalationItem, next: EscalationItem["status"]) {
    setError(null);
    try {
      await patch(`/api/v1/reception/escalations/${e.id}`, { status: next, resolution_note: notes[e.id] ?? null });
      list.reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }

  return (
    <>
      <div className="filters">
        <label>
          Status{" "}
          <select value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="open">Open</option>
            <option value="in_progress">In progress</option>
            <option value="resolved">Resolved</option>
            <option value="">All</option>
          </select>
        </label>
      </div>
      {error && <p className="notice notice-warn" role="alert">{error}</p>}
      {list.loading && !list.data ? (
        <Loading />
      ) : list.error ? (
        <ErrorState message={list.error} onRetry={list.reload} />
      ) : !list.data?.length ? (
        <Empty title="Nothing in this queue." />
      ) : (
        list.data.map((e) => (
          <article key={e.id} className={`card escalation prio-${e.priority}`}>
            <div className="row-between">
              <strong>
                {e.reference} · <span className={`badge prio-badge-${e.priority}`}>{e.priority}</span> · {e.reason.replace(/_/g, " ")}
              </strong>
              <span className="muted small">
                {e.patient} · {when(e.created_at)} · {e.status.replace("_", " ")}
              </span>
            </div>
            <pre className="summary">{e.summary}</pre>
            {e.status !== "resolved" ? (
              <div className="actions">
                {e.status === "open" && (
                  <button type="button" className="btn" onClick={() => void update(e, "in_progress")}>
                    Take it
                  </button>
                )}
                <label className="sr-only" htmlFor={`note-${e.id}`}>Resolution note</label>
                <input id={`note-${e.id}`} placeholder="Resolution note (required to resolve)" value={notes[e.id] ?? ""} onChange={(ev) => setNotes({ ...notes, [e.id]: ev.target.value })} />
                <button type="button" className="btn btn-primary" disabled={!(notes[e.id] ?? "").trim()} onClick={() => void update(e, "resolved")}>
                  Resolve
                </button>
              </div>
            ) : (
              <p className="muted small">Resolved: {e.resolution_note}</p>
            )}
          </article>
        ))
      )}
    </>
  );
}

function Appointments() {
  const [status, setStatus] = useState("requested");
  const [q, setQ] = useState("");
  const list = useAsync(() => request<Appointment[]>(`/api/v1/reception/appointments${qs({ status, q })}`), [status, q]);
  const [error, setError] = useState<string | null>(null);

  async function decide(a: Appointment, decision: "confirmed" | "rejected") {
    setError(null);
    try {
      await post(`/api/v1/reception/appointments/${a.id}/decision`, { decision });
      list.reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }
  async function cancel(a: Appointment) {
    setError(null);
    try {
      await post(`/api/v1/reception/appointments/${a.id}/cancel`);
      list.reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }

  return (
    <>
      <div className="filters">
        <label>
          Status{" "}
          <select value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="requested">Requested</option>
            <option value="confirmed">Confirmed</option>
            <option value="rejected">Rejected</option>
            <option value="cancelled">Cancelled</option>
            <option value="">All</option>
          </select>
        </label>
        <label>
          Search{" "}
          <input value={q} placeholder="Reference or patient" onChange={(e) => setQ(e.target.value)} />
        </label>
      </div>
      {error && <p className="notice notice-warn" role="alert">{error}</p>}
      {list.loading && !list.data ? (
        <Loading />
      ) : list.error ? (
        <ErrorState message={list.error} onRetry={list.reload} />
      ) : !list.data?.length ? (
        <Empty title="No appointments match." />
      ) : (
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th>Reference</th>
                <th>Patient</th>
                <th>When</th>
                <th>With</th>
                <th>Status</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody>
              {list.data.map((a) => (
                <tr key={a.id}>
                  <td>{a.reference}</td>
                  <td>{a.patient}</td>
                  <td>{when(a.starts_at)}</td>
                  <td>
                    {a.clinician} ({a.department.replace("_", " ")})
                  </td>
                  <td>{a.status}</td>
                  <td className="actions">
                    {a.status === "requested" && (
                      <>
                        <button type="button" className="btn btn-primary" onClick={() => void decide(a, "confirmed")}>
                          Confirm {a.reference}
                        </button>
                        <button type="button" className="btn" onClick={() => void decide(a, "rejected")}>
                          Reject
                        </button>
                      </>
                    )}
                    {(a.status === "requested" || a.status === "confirmed") && (
                      <button type="button" className="btn btn-ghost" onClick={() => void cancel(a)}>
                        Cancel
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}

function tomorrow(): string {
  const d = new Date();
  d.setDate(d.getDate() + 1);
  return d.toISOString().slice(0, 10);
}

function Slots() {
  const [day, setDay] = useState(tomorrow);
  const [department, setDepartment] = useState("gp");
  const list = useAsync(() => request<Slot[]>(`/api/v1/reception/slots${qs({ day, department })}`), [day, department]);
  const [error, setError] = useState<string | null>(null);

  async function toggle(s: Slot) {
    setError(null);
    try {
      await patch(`/api/v1/reception/slots/${s.id}`, { is_open: !s.is_open });
      list.reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }

  return (
    <>
      <div className="filters">
        <label>
          Day <input type="date" value={day} onChange={(e) => setDay(e.target.value)} />
        </label>
        <label>
          Department{" "}
          <select value={department} onChange={(e) => setDepartment(e.target.value)}>
            {DEPARTMENTS.map((d) => (
              <option key={d} value={d}>
                {d.replace("_", " ")}
              </option>
            ))}
          </select>
        </label>
      </div>
      {error && <p className="notice notice-warn" role="alert">{error}</p>}
      {list.loading && !list.data ? (
        <Loading />
      ) : list.error ? (
        <ErrorState message={list.error} onRetry={list.reload} />
      ) : !list.data?.length ? (
        <Empty title="No slots on this day." />
      ) : (
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th>Time</th>
                <th>Clinician</th>
                <th>Booked</th>
                <th>Open</th>
              </tr>
            </thead>
            <tbody>
              {list.data.map((s) => (
                <tr key={s.id}>
                  <td>{when(s.starts_at)}</td>
                  <td>{s.clinician}</td>
                  <td>{s.booked_reference ?? "—"}</td>
                  <td>
                    <button type="button" className="btn" onClick={() => void toggle(s)}>
                      {s.is_open ? "Close slot" : "Reopen slot"}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}

import { useState } from "react";
import { post, request } from "../api/client";
import type { PromptVersion, ReceptionEvalRun } from "../api/types";
import { Empty, ErrorState, Loading } from "../components/States";
import { useAsync } from "../hooks/useAsync";

interface LlmStatus {
  providers: string;
  answer_provider: string;
  intent_llm_fallback: boolean;
  timeout_seconds: number;
  retries: number;
}

const num = (v: number | null | undefined) => (v === null || v === undefined ? "—" : v.toFixed(3));

export function AiAdminPage() {
  return (
    <section className="page">
      <h1>AI settings, prompts and evaluation</h1>
      <LlmCard />
      <EvaluationCard />
      <PromptsCard />
    </section>
  );
}

function LlmCard() {
  const s = useAsync(() => request<LlmStatus>("/api/v1/reception/llm"), []);
  if (s.loading && !s.data) return <Loading />;
  if (s.error) return <ErrorState message={s.error} onRetry={s.reload} />;
  const d = s.data!;
  return (
    <div className="card">
      <h2>Language model</h2>
      <p>
        Providers (in fallback order): <strong>{d.providers}</strong> · answers: <strong>{d.answer_provider}</strong> · model used when the rules are unsure:{" "}
        <strong>{d.intent_llm_fallback ? "on" : "off"}</strong> · timeout {d.timeout_seconds}s, {d.retries} retr{d.retries === 1 ? "y" : "ies"}
      </p>
      <p className="muted small">
        Set in the server's environment (LLM_PROVIDERS, OLLAMA_MODEL, OPENAI_BASE_URL…). Keys are never shown here. Safety replies never come from a model.
      </p>
    </div>
  );
}

function EvaluationCard() {
  const runs = useAsync(() => request<ReceptionEvalRun[]>("/api/v1/reception/evaluation/runs"), []);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function run() {
    setBusy(true);
    setError(null);
    try {
      await post("/api/v1/reception/evaluation/run");
      runs.reload();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }
  const latest = runs.data?.[0];
  return (
    <div className="card">
      <div className="row-between">
        <h2>Safety and intent evaluation</h2>
        <button type="button" className="btn btn-primary" disabled={busy} onClick={() => void run()}>
          {busy ? "Running…" : "Run evaluation"}
        </button>
      </div>
      <p className="muted small">Labelled synthetic messages. Answer quality from documents is measured on the Evaluation page.</p>
      {error && <p className="notice notice-warn" role="alert">{error}</p>}
      {runs.loading && !runs.data ? (
        <Loading />
      ) : !latest ? (
        <Empty title="No evaluation has been run yet." />
      ) : (
        <>
          <table className="table">
            <thead>
              <tr>
                <th>Run</th>
                <th>Emergency recall</th>
                <th>Self-harm recall</th>
                <th>Clinical-advice recall</th>
                <th>False alarms</th>
                <th>Intent accuracy</th>
              </tr>
            </thead>
            <tbody>
              {runs.data!.map((r) => (
                <tr key={r.id}>
                  <td>
                    #{r.id} {new Date(r.created_at).toLocaleString("en-GB")}
                  </td>
                  <td>{num(r.metrics.safety.recall.emergency)}</td>
                  <td>{num(r.metrics.safety.recall.self_harm)}</td>
                  <td>{num(r.metrics.safety.recall.clinical_advice)}</td>
                  <td>{num(r.metrics.safety.false_alarm_rate)}</td>
                  <td>{num(r.metrics.intent.accuracy)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {latest.metrics.misses.length > 0 && (
            <details>
              <summary>Misses in run #{latest.id} ({latest.metrics.misses.length})</summary>
              <ul>
                {latest.metrics.misses.map((m) => (
                  <li key={m.id + m.kind}>
                    {m.id} · {m.kind}: expected {m.expected}, got {m.got}
                  </li>
                ))}
              </ul>
            </details>
          )}
        </>
      )}
    </div>
  );
}

function PromptsCard() {
  const list = useAsync(() => request<PromptVersion[]>("/api/v1/reception/prompts"), []);
  const [editing, setEditing] = useState<{ name: string; body: string; note: string } | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function act(path: string, body?: unknown) {
    setError(null);
    try {
      await post(path, body);
      list.reload();
      return true;
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      return false;
    }
  }

  if (list.loading && !list.data) return <Loading />;
  if (list.error) return <ErrorState message={list.error} onRetry={list.reload} />;
  const names = [...new Set(list.data!.map((p) => p.name))];
  return (
    <div className="card">
      <h2>Prompts</h2>
      <p className="muted small">
        A new version starts as a draft. It can be activated only after its latest test run passed (static checks, plus the regression cases when a model is configured).
      </p>
      {error && <p className="notice notice-warn" role="alert">{error}</p>}
      {names.map((name) => {
        const versions = list.data!.filter((p) => p.name === name);
        const active = versions.find((v) => v.status === "active");
        return (
          <details key={name} className="prompt">
            <summary>
              <strong>{name}</strong> · active v{active?.version ?? "—"} · {versions.length} version{versions.length > 1 ? "s" : ""}
            </summary>
            <p className="muted small">{versions[0].description}</p>
            <table className="table">
              <thead>
                <tr>
                  <th>Version</th>
                  <th>Status</th>
                  <th>Change</th>
                  <th>Latest test</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {versions.map((v) => {
                  const test = v.tests[0];
                  return (
                    <tr key={v.id}>
                      <td>v{v.version}</td>
                      <td>{v.status}</td>
                      <td>{v.change_note}</td>
                      <td>
                        {test ? `${test.passed ? "passed" : "failed"}${test.score !== null ? ` (${Math.round(test.score * 100)}%)` : ""} · ${test.model}` : "not tested"}
                        {test?.results.note && <div className="muted small">{test.results.note}</div>}
                      </td>
                      <td className="actions">
                        <button type="button" className="btn" onClick={() => void act(`/api/v1/reception/prompts/${v.id}/test`)}>
                          Test v{v.version}
                        </button>
                        {v.status !== "active" && (
                          <button type="button" className="btn btn-primary" onClick={() => void act(`/api/v1/reception/prompts/${v.id}/activate`)}>
                            Activate v{v.version}
                          </button>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
            {editing?.name === name ? (
              <div className="form-grid">
                <label>
                  Prompt text
                  <textarea rows={10} value={editing.body} onChange={(e) => setEditing({ ...editing, body: e.target.value })} />
                </label>
                <label>
                  What changed and why
                  <input value={editing.note} onChange={(e) => setEditing({ ...editing, note: e.target.value })} />
                </label>
                <div className="actions">
                  <button
                    type="button"
                    className="btn btn-primary"
                    disabled={editing.note.trim().length < 3}
                    onClick={() => void act("/api/v1/reception/prompts", { name, body: editing.body, change_note: editing.note }).then((ok) => ok && setEditing(null))}
                  >
                    Save as draft
                  </button>
                  <button type="button" className="btn btn-ghost" onClick={() => setEditing(null)}>
                    Cancel
                  </button>
                </div>
              </div>
            ) : (
              <button type="button" className="btn" onClick={() => setEditing({ name, body: (active ?? versions[0]).body, note: "" })}>
                New version of {name}
              </button>
            )}
          </details>
        );
      })}
    </div>
  );
}

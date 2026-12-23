import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Me, ReceptionReply, Role } from "../api/types";
import App from "../App";
import { AuthProvider } from "../auth/AuthContext";
import { type Call, mockApi } from "./mockApi";

function me(role: Role): Me {
  return {
    id: 1,
    email: `${role}@riverside.local`,
    full_name: role,
    is_platform_admin: false,
    workspace_id: 1,
    workspace_name: "Riverside Health Centre",
    role,
    memberships: [{ workspace_id: 1, workspace_name: "Riverside Health Centre", workspace_slug: "riverside", role }],
    is_guest: false,
  } as Me;
}

function renderAt(path: string, role: Role, routes: Record<string, unknown> = {}, status: Record<string, number> = {}): Call[] {
  sessionStorage.setItem("ragkb.token", "t");
  const calls = mockApi((call) => {
    const key = `${call.method} ${call.url.split("?")[0]}`;
    if (key === "GET /api/v1/auth/me") return { json: me(role) };
    if (key in routes) return { status: status[key] ?? 200, json: routes[key] };
    return undefined;
  });
  render(
    <MemoryRouter initialEntries={[path]}>
      <AuthProvider>
        <App />
      </AuthProvider>
    </MemoryRouter>,
  );
  return calls;
}

const reply = (over: Partial<ReceptionReply>): ReceptionReply => ({
  session_id: 11,
  language: "en",
  text: "",
  kind: "info",
  intent: "opening_hours",
  confidence: 0.9,
  safety_level: "none",
  citations: [],
  escalation: null,
  appointment: null,
  choices: [],
  ...over,
});

afterEach(() => {
  vi.unstubAllGlobals();
  sessionStorage.clear();
});

describe("patient reception chat", () => {
  it("always shows the emergency banner and answers with a cited source", async () => {
    const calls = renderAt("/", "reader", {
      "POST /api/v1/reception/message": reply({
        text: "Our opening hours are Monday to Friday, 08:00 to 18:30. [1]",
        citations: [{ marker: 1, document_id: 3, document_title: "Opening hours", page_number: 1, excerpt: "" }],
      }),
    });
    expect(await screen.findByRole("alert")).toHaveTextContent("Call 999");
    await userEvent.type(screen.getByLabelText("Type your message"), "When are you open?");
    await userEvent.click(screen.getByRole("button", { name: "Send" }));
    expect(await screen.findByText(/08:00 to 18:30/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Opening hours/ })).toHaveAttribute("href", "/documents/3/pages/1");
    const sent = calls.find((c) => c.method === "POST" && c.url.endsWith("/reception/message"));
    expect(sent?.body).toMatchObject({ text: "When are you open?", language: "en", channel: "text" });
  });

  it("switches the interface and requests to Telugu, sends quick replies and keeps the session", async () => {
    const calls = renderAt("/", "reader", {
      "POST /api/v1/reception/message": reply({ language: "te", kind: "appointment", text: "ఏ సమయం?", choices: ["Mon 10:00"] }),
    });
    await userEvent.selectOptions(await screen.findByLabelText("Language"), "te");
    expect(screen.getByRole("alert")).toHaveTextContent("999");
    await userEvent.type(screen.getByLabelText("మీ సందేశం రాయండి"), "అపాయింట్‌మెంట్ కావాలి");
    await userEvent.click(screen.getByRole("button", { name: "పంపండి" }));
    await userEvent.click(await screen.findByRole("button", { name: "Mon 10:00" }));
    const posts = calls.filter((c) => c.method === "POST" && c.url.endsWith("/reception/message"));
    await waitFor(() => expect(posts.length).toBe(2));
    expect(posts[0].body).toMatchObject({ language: "te" });
    expect(posts[1].body).toMatchObject({ text: "Mon 10:00", session_id: 11 });
  });

  it("deletes the conversation on request", async () => {
    const calls = renderAt("/", "reader", {
      "POST /api/v1/reception/message": reply({ text: "Hello" }),
      "DELETE /api/v1/reception/sessions/11": {},
    });
    await userEvent.type(await screen.findByLabelText("Type your message"), "hi");
    await userEvent.click(screen.getByRole("button", { name: "Send" }));
    await userEvent.click(await screen.findByRole("button", { name: "Delete this conversation" }));
    expect(await screen.findByText("This conversation has been deleted.")).toBeInTheDocument();
    expect(calls.some((c) => c.method === "DELETE" && c.url.endsWith("/reception/sessions/11"))).toBe(true);
  });

  it("says plainly when the browser has no speech input", async () => {
    renderAt("/", "reader");
    expect(await screen.findByText(/Voice input is not available in this browser/)).toBeInTheDocument();
  });

  it("asks for consent before using a supported speech engine and sends the transcript as voice", async () => {
    class FakeRecognition {
      lang = "";
      interimResults = false;
      maxAlternatives = 1;
      onresult: ((e: unknown) => void) | null = null;
      onerror: ((e: unknown) => void) | null = null;
      onend: (() => void) | null = null;
      start() {
        setTimeout(() => {
          this.onresult?.({ results: [[{ transcript: "cancel my appointment", confidence: 0.9 }]] });
          this.onend?.();
        }, 0);
      }
      abort() {
        this.onend?.();
      }
    }
    vi.stubGlobal("webkitSpeechRecognition", FakeRecognition);
    const calls = renderAt("/", "reader", { "POST /api/v1/reception/message": reply({ text: "Which appointment?" }) });
    const speak = await screen.findByRole("button", { name: /Speak/ });
    expect(speak).toBeDisabled();
    await userEvent.click(screen.getByLabelText(/I agree to use voice/));
    await userEvent.click(speak);
    expect(await screen.findByText("Which appointment?")).toBeInTheDocument();
    const sent = calls.find((c) => c.url.endsWith("/reception/message"));
    expect(sent?.body).toMatchObject({ text: "cancel my appointment", channel: "voice" });
  });
});

describe("reception desk", () => {
  it("is hidden from patients", async () => {
    renderAt("/desk", "reader");
    expect(await screen.findByLabelText("Type your message")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Reception desk" })).toBeNull();
  });

  it("shows 'no data yet' instead of invented rates when nothing was recorded", async () => {
    renderAt("/desk", "editor", {
      "GET /api/v1/reception/metrics": {
        days: 30, messages: 0, conversations: 0, by_outcome: {}, by_intent: {}, by_safety_level: {}, by_channel: {},
        handover_rate: null, clarification_rate: null, answered_from_documents_rate: null, avg_latency_ms: null, p95_latency_ms: null,
        open_escalations_by_priority: {}, appointments_by_status: {},
      },
    });
    expect(await screen.findByRole("heading", { name: "Reception desk" })).toBeInTheDocument();
    expect((await screen.findAllByText("no data yet")).length).toBe(4);
  });

  it("confirms a requested appointment", async () => {
    const calls = renderAt("/desk", "editor", {
      "GET /api/v1/reception/metrics": { days: 30, messages: 0, conversations: 0, by_outcome: {}, by_intent: {}, by_safety_level: {}, by_channel: {}, handover_rate: null, clarification_rate: null, answered_from_documents_rate: null, avg_latency_ms: null, p95_latency_ms: null, open_escalations_by_priority: {}, appointments_by_status: {} },
      "GET /api/v1/reception/appointments": [
        { id: 5, reference: "APT-00005", status: "requested", department: "gp", clinician: "Dr A. Patel", starts_at: "2027-01-04T10:00:00+00:00", patient: "Sam Example", decision_note: null, created_at: "2026-12-23T09:00:00+00:00" },
      ],
      "POST /api/v1/reception/appointments/5/decision": {},
    });
    await userEvent.click(await screen.findByRole("tab", { name: "Appointment requests" }));
    await userEvent.click(await screen.findByRole("button", { name: "Confirm APT-00005" }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.url.endsWith("/appointments/5/decision"))).toBe(true));
    expect(calls.find((c) => c.url.endsWith("/appointments/5/decision"))?.body).toEqual({ decision: "confirmed" });
  });

  it("needs a note before resolving an escalation", async () => {
    const calls = renderAt("/desk", "editor", {
      "GET /api/v1/reception/metrics": { days: 30, messages: 0, conversations: 0, by_outcome: {}, by_intent: {}, by_safety_level: {}, by_channel: {}, handover_rate: null, clarification_rate: null, answered_from_documents_rate: null, avg_latency_ms: null, p95_latency_ms: null, open_escalations_by_priority: {}, appointments_by_status: {} },
      "GET /api/v1/reception/escalations": [
        { id: 2, reference: "ESC-00002", reason: "emergency", priority: "emergency", status: "open", summary: "Patient reported chest pain.", patient: "Sam Example", assigned_to: null, resolution_note: null, created_at: "2026-12-23T09:00:00+00:00", resolved_at: null },
      ],
      "PATCH /api/v1/reception/escalations/2": {},
    });
    await userEvent.click(await screen.findByRole("tab", { name: "Escalations" }));
    const resolve = await screen.findByRole("button", { name: "Resolve" });
    expect(resolve).toBeDisabled();
    await userEvent.type(screen.getByLabelText("Resolution note"), "Called back, advised 999.");
    await userEvent.click(resolve);
    await waitFor(() => expect(calls.some((c) => c.method === "PATCH")).toBe(true));
    expect(calls.find((c) => c.method === "PATCH")?.body).toEqual({ status: "resolved", resolution_note: "Called back, advised 999." });
  });
});

describe("AI admin", () => {
  it("shows why a prompt version was not activated", async () => {
    renderAt("/ai", "admin", {
      "GET /api/v1/reception/llm": { providers: "ollama", answer_provider: "extractive", intent_llm_fallback: false, timeout_seconds: 30, retries: 1 },
      "GET /api/v1/reception/evaluation/runs": [],
      "GET /api/v1/reception/prompts": [
        { id: 7, name: "information_answer", version: 2, status: "draft", description: "Answers from documents", body: "x", variables: [], change_note: "shorter", created_by: 1, created_at: "2026-12-23T09:00:00+00:00", activated_at: null, tests: [] },
      ],
      "POST /api/v1/reception/prompts/7/activate": { detail: "Version 2 has no passing test run; run the tests first." },
    }, { "POST /api/v1/reception/prompts/7/activate": 409 });
    expect(await screen.findByText("No evaluation has been run yet.")).toBeInTheDocument();
    await userEvent.click(await screen.findByText("information_answer"));
    await userEvent.click(screen.getByRole("button", { name: "Activate v2" }));
    expect(await screen.findByText(/no passing test run/)).toBeInTheDocument();
  });

  it("is admin only", async () => {
    renderAt("/ai", "editor");
    expect(await screen.findByLabelText("Type your message")).toBeInTheDocument();
  });
});

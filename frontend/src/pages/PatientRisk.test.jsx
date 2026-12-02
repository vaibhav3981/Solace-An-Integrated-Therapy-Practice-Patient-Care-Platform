import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { beforeEach, describe, expect, it, vi } from "vitest";
import PatientRisk, { RiskHistoryChart } from "./PatientRisk.jsx";

const state = vi.hoisted(() => ({
  auth: { user: { role: "ADMIN" } },
  api: { getPatient: vi.fn(), getRiskHistory: vi.fn(), listRiskAlerts: vi.fn(), previewRisk: vi.fn(), computeRisk: vi.fn(), acknowledgeRiskAlert: vi.fn(), resolveRiskAlert: vi.fn(), dismissRiskAlert: vi.fn() },
}));
const mocks = state.api;
vi.mock("../lib/api.js", () => ({ api: state.api }));
vi.mock("../auth/AuthContext.jsx", () => ({ useAuth: () => state.auth }));

const patient = { id: 7, full_name: "Marta Multi Signal" };
const requirements = { windows: { baseline_days: 60, recent_days: 14 }, signals: { mood: { baseline_minimum: 4, recent_minimum: 2 }, sentiment: { baseline_minimum: 3, recent_minimum: 1 }, attendance: { baseline_minimum: 3, recent_minimum: 1 } } };
const risk = { risk_score_id: 1, patient_id: 7, algorithm_version: "relapse-early-warning-v1", risk_score: .655, risk_level: "HIGH", confidence: "MODERATE", computed_at: "2026-07-15T12:00:00", windows: { baseline_start: "2026-05-02", baseline_end: "2026-07-01", recent_start: "2026-07-01", recent_end: "2026-07-15" }, requirements, effective_weights: { mood: .45, sentiment: .3, attendance: .25 }, data_quality: [], summary: "Meaningful change from personal baseline. Requires clinician review.", signals: { mood: { available: true, record_count_baseline: 4, record_count_recent: 2, baseline_mean: 7.1, recent_mean: 4.5, standardized_change: 2.1, contribution: .36, effective_weight: .45 }, sentiment: { available: true, record_count_baseline: 3, record_count_recent: 1, baseline_mean: .31, recent_mean: -.28, standardized_change: 2, contribution: .195, effective_weight: .3 }, attendance: { available: true, record_count_baseline: 3, record_count_recent: 1, baseline_event_rate: .1, recent_event_rate: .5, recent_no_shows: 1, recent_cancellations: 1, recent_completed: 0, contribution: .1, effective_weight: .25 } } };
const alert = { id: 9, patient_id: 7, risk_score_id: 1, alert_level: "HIGH", status: "OPEN", created_at: "2026-07-15T12:00:00", trigger_reason: "Crossed into HIGH" };
function renderPage() { return render(<MemoryRouter initialEntries={["/patients/7/risk-monitoring"]}><Routes><Route path="/patients/:id/risk-monitoring" element={<PatientRisk />} /></Routes></MemoryRouter>); }

describe("Patient risk detail", () => {
  beforeEach(() => {
    vi.clearAllMocks(); state.auth = { user: { role: "ADMIN" } }; mocks.getPatient.mockResolvedValue(patient); mocks.getRiskHistory.mockResolvedValue([risk]); mocks.listRiskAlerts.mockResolvedValue([alert]); mocks.previewRisk.mockResolvedValue(risk); mocks.computeRisk.mockResolvedValue({ risk, alert: null, alert_created: false }); mocks.acknowledgeRiskAlert.mockResolvedValue({}); mocks.resolveRiskAlert.mockResolvedValue({}); mocks.dismissRiskAlert.mockResolvedValue({});
  });

  it("renders loading, latest level, separate confidence, and all signal contributions", async () => {
    let resolve; mocks.getPatient.mockReturnValue(new Promise((done) => { resolve = done; }));
    renderPage(); expect(screen.getByText("Loading personalized baseline evidence…")).toBeInTheDocument(); resolve(patient);
    expect(await screen.findByText("66% risk signal")).toBeInTheDocument();
    expect(screen.getAllByText("HIGH").length).toBeGreaterThan(0); expect(screen.getByText("MODERATE confidence")).toBeInTheDocument();
    expect(screen.getByText("Mood change")).toBeInTheDocument(); expect(screen.getAllByText("Session-note sentiment").length).toBeGreaterThan(0); expect(screen.getAllByText("Attendance").length).toBeGreaterThan(0);
    expect(screen.getByText("Evidence readiness")).toBeInTheDocument();
    expect(screen.getAllByText("Baseline: 4 / 4").length).toBeGreaterThan(0);
  });

  it("renders explicit insufficient-data signal cards", async () => {
    mocks.getRiskHistory.mockResolvedValue([{ ...risk, risk_score: null, risk_level: "INSUFFICIENT_DATA", confidence: "LOW", signals: { mood: { available: false, reason: "Insufficient mood history", record_count_baseline: 1, record_count_recent: 1 }, sentiment: { available: false, reason: "Insufficient session-note sentiment history" }, attendance: { available: false, reason: "Insufficient attendance history" } } }]);
    renderPage();
    expect(await screen.findByText("Insufficient data")).toBeInTheDocument();
    expect(screen.getAllByText("Unavailable")).toHaveLength(3);
  });

  it("shows an unchanged preview separately, preserves history, and closes cleanly", async () => {
    renderPage(); await screen.findByText("66% risk signal");
    fireEvent.click(screen.getByRole("button", { name: "Preview signal" }));
    expect(await screen.findByText("Current read-only preview")).toBeInTheDocument();
    expect(screen.getByText("No visible signal change from the latest stored calculation.")).toBeInTheDocument();
    expect(screen.getByText("Preview has not been added to risk history.")).toBeInTheDocument();
    expect(screen.getByText("1 stored calculation")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Close preview" }));
    expect(screen.queryByText("Current read-only preview")).not.toBeInTheDocument();
    expect(screen.getByText("66% risk signal")).toBeInTheDocument();
  });

  it("explains changed and insufficient-data previews without fake percentages", async () => {
    mocks.previewRisk.mockResolvedValueOnce({ ...risk, risk_score: .34, risk_level: "ELEVATED", confidence: "LOW", signals: { ...risk.signals, mood: { ...risk.signals.mood, contribution: .2 } } });
    const view = renderPage(); await screen.findByText("66% risk signal");
    fireEvent.click(screen.getByRole("button", { name: "Preview signal" }));
    expect(await screen.findByText("Risk level changed HIGH → ELEVATED.")).toBeInTheDocument();
    expect(screen.getByText("Numerical signal changed 66% → 34%.")).toBeInTheDocument();
    view.unmount();
    mocks.previewRisk.mockResolvedValue({ ...risk, risk_score: null, risk_level: "INSUFFICIENT_DATA", confidence: "LOW", signals: { mood: { available: false, record_count_baseline: 1, record_count_recent: 1 }, sentiment: { available: false, record_count_baseline: 0, record_count_recent: 0 }, attendance: { available: false, record_count_baseline: 0, record_count_recent: 0 } } });
    renderPage(); await screen.findByText("66% risk signal");
    fireEvent.click(screen.getByRole("button", { name: "Preview signal" }));
    expect(await screen.findByText("No numerical signal")).toBeInTheDocument();
    expect(screen.queryByText("0%", { exact: true })).not.toBeInTheDocument();
  });

  it("handles recompute API failure", async () => {
    renderPage(); await screen.findByText("66% risk signal");
    mocks.computeRisk.mockRejectedValue(Object.assign(new Error("Compute unavailable"), { status: 500, hasServerDetail: true }));
    fireEvent.click(screen.getByRole("button", { name: "Recompute and store" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Compute unavailable");
  });

  it("validates resolution notes and persists refreshed status", async () => {
    renderPage(); await screen.findByText("Crossed into HIGH");
    fireEvent.click(screen.getByRole("button", { name: "Resolve" }));
    fireEvent.click(screen.getByRole("button", { name: "Confirm resolve" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Resolution requires a short note");
    const textarea = screen.getByText("Resolution note").parentElement.querySelector("textarea");
    fireEvent.change(textarea, { target: { value: "Follow-up completed" } });
    mocks.listRiskAlerts.mockResolvedValueOnce([{ ...alert, status: "RESOLVED", resolution_note: "Follow-up completed" }]);
    fireEvent.click(screen.getByRole("button", { name: "Confirm resolve" }));
    await waitFor(() => expect(mocks.resolveRiskAlert).toHaveBeenCalledWith(9, "Follow-up completed"));
    expect(await screen.findByText(/Alert resolved/)).toBeInTheDocument();
    expect(await screen.findByText("RESOLVED")).toBeInTheDocument();
    expect(screen.getByText(/Follow-up note: Follow-up completed/)).toBeInTheDocument();
  });

  it("requires a dismissal reason and keeps dismissed history after reload", async () => {
    renderPage(); await screen.findByText("Crossed into HIGH");
    fireEvent.click(screen.getByRole("button", { name: "Dismiss" }));
    fireEvent.click(screen.getByRole("button", { name: "Confirm dismiss" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Dismissal requires a short note");
    const textarea = screen.getByText("Dismissal reason").parentElement.querySelector("textarea");
    fireEvent.change(textarea, { target: { value: "Duplicate clinical context" } });
    mocks.listRiskAlerts.mockResolvedValueOnce([{ ...alert, status: "DISMISSED", resolution_note: "Duplicate clinical context" }]);
    fireEvent.click(screen.getByRole("button", { name: "Confirm dismiss" }));
    await waitFor(() => expect(mocks.dismissRiskAlert).toHaveBeenCalledWith(9, "Duplicate clinical context"));
    expect(await screen.findByText("DISMISSED")).toBeInTheDocument();
    expect(screen.getByText(/Follow-up note: Duplicate clinical context/)).toBeInTheDocument();
  });

  it("supports acknowledgement", async () => {
    renderPage(); await screen.findByText("Crossed into HIGH");
    fireEvent.click(screen.getByRole("button", { name: "Acknowledge" }));
    fireEvent.click(screen.getByRole("button", { name: "Confirm acknowledge" }));
    await waitFor(() => expect(mocks.acknowledgeRiskAlert).toHaveBeenCalledWith(9, null));
  });

  it("hides the admin-only dismiss action from therapists", async () => {
    state.auth = { user: { role: "THERAPIST" } };
    renderPage(); await screen.findByText("Crossed into HIGH");
    expect(screen.getByRole("button", { name: "Acknowledge" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Resolve" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Dismiss" })).not.toBeInTheDocument();
  });
});

describe("Risk history chart", () => {
  it("renders empty and one-record states safely with accessible fallback", () => {
    const view = render(<RiskHistoryChart history={[]} />);
    expect(screen.getByText("No numerical risk history")).toBeInTheDocument(); view.unmount();
    render(<RiskHistoryChart history={[risk]} />);
    expect(screen.getByRole("img", { name: "Risk history with 1 numerical record" })).toBeInTheDocument();
    expect(screen.getByText("Full calculation audit (1)")).toBeInTheDocument();
  });

  it("excludes null and invalid values, orders numerical points, and retains the audit", () => {
    render(<RiskHistoryChart history={[{ ...risk, risk_score_id: 2, risk_score: .8, computed_at: "2026-07-20" }, { ...risk, risk_score_id: 3, risk_score: null, risk_level: "INSUFFICIENT_DATA", computed_at: "2026-07-18" }, { ...risk, risk_score_id: 1, risk_score: .2, computed_at: "2026-07-10" }]} />);
    expect(screen.getByRole("img", { name: "Risk history with 2 numerical records" })).toBeInTheDocument();
    const titles = document.querySelectorAll("circle title");
    expect(titles[0]).toHaveTextContent("20%"); expect(titles[1]).toHaveTextContent("80%");
    expect(screen.getByText(/1 earlier calculation had insufficient evidence/)).toBeInTheDocument();
    fireEvent.click(screen.getByText("Full calculation audit (3)"));
    expect(screen.getByText("No numerical signal — insufficient evidence")).toBeInTheDocument();
    expect(screen.queryByText("0% numerical signal")).not.toBeInTheDocument();
  });
});

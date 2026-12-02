import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { beforeEach, describe, expect, it, vi } from "vitest";
import RiskMonitoring from "./RiskMonitoring.jsx";

const state = vi.hoisted(() => ({
  auth: { user: { role: "ADMIN" } },
  api: { getRiskOverview: vi.fn(), listTherapists: vi.fn(), recomputeAllRisk: vi.fn(), acknowledgeRiskAlert: vi.fn() },
}));
vi.mock("../auth/AuthContext.jsx", () => ({ useAuth: () => state.auth }));
vi.mock("../lib/api.js", () => ({ api: state.api }));

const risk = { risk_score_id: 1, patient_id: 7, algorithm_version: "relapse-early-warning-v1", risk_score: .68, risk_level: "HIGH", confidence: "MODERATE", windows: {}, signals: {}, effective_weights: {}, data_quality: [], summary: "Meaningful change from personal baseline. Requires clinician review.", computed_at: "2026-07-15T12:00:00" };
const overview = { patients: [{ patient_id: 7, patient_name: "Rina", therapist_id: 2, risk }], alerts: [{ id: 4, patient_id: 7, risk_score_id: 1, alert_level: "HIGH", status: "OPEN", created_at: "2026-07-15T12:00:00", trigger_reason: "Crossed into HIGH" }], counts: { open_alerts: 1, elevated_patients: 0, high_patients: 1, acknowledged_alerts: 0, resolved_alerts: 0, insufficient_patients: 0 }, last_background_run: null };

function renderPage() { return render(<MemoryRouter><RiskMonitoring /></MemoryRouter>); }

describe("Risk monitoring dashboard", () => {
  beforeEach(() => {
    vi.clearAllMocks(); state.auth = { user: { role: "ADMIN" } };
    state.api.getRiskOverview.mockResolvedValue(overview);
    state.api.listTherapists.mockResolvedValue([{ id: 2, full_name: "Dr. One" }]);
    state.api.recomputeAllRisk.mockResolvedValue({ succeeded: 1, failed: 0, alerts_created: 0 });
    state.api.acknowledgeRiskAlert.mockResolvedValue({});
  });

  it("renders loading then practice-wide patient and alert cards", async () => {
    let resolve; state.api.getRiskOverview.mockReturnValue(new Promise((done) => { resolve = done; }));
    renderPage(); expect(screen.getByText("Loading early-warning signals…")).toBeInTheDocument();
    resolve(overview);
    expect(await screen.findByText("Rina")).toBeInTheDocument();
    expect(screen.getByText("Crossed into HIGH")).toBeInTheDocument();
    expect(screen.getByText("68%")).toBeInTheDocument();
  });

  it("renders explicit empty patient and alert states", async () => {
    state.api.getRiskOverview.mockResolvedValue({ ...overview, patients: [], alerts: [], counts: {} });
    renderPage();
    expect(await screen.findByText("No patients match these filters")).toBeInTheDocument();
    expect(screen.getByText("No alerts match these filters")).toBeInTheDocument();
  });

  it("applies filters and includes admin therapist control", async () => {
    renderPage(); await screen.findByText("Rina");
    expect(screen.getByText("Dr. One")).toBeInTheDocument();
    const select = screen.getByText("Risk level").parentElement.querySelector("select");
    fireEvent.change(select, { target: { value: "HIGH" } });
    await waitFor(() => expect(state.api.getRiskOverview).toHaveBeenLastCalledWith(expect.stringContaining("risk_level=HIGH")));
  });

  it("therapist sees scoped response and no practice-wide recompute", async () => {
    state.auth = { user: { role: "THERAPIST" } };
    renderPage(); await screen.findByText("Rina");
    expect(screen.queryByRole("button", { name: "Recompute active patients" })).not.toBeInTheDocument();
    expect(state.api.listTherapists).not.toHaveBeenCalled();
  });

  it("supports admin recompute and alert acknowledgement", async () => {
    renderPage(); await screen.findByText("Rina");
    fireEvent.click(screen.getByRole("button", { name: "Recompute active patients" }));
    await waitFor(() => expect(state.api.recomputeAllRisk).toHaveBeenCalled());
    fireEvent.click(screen.getByRole("button", { name: "Acknowledge" }));
    await waitFor(() => expect(state.api.acknowledgeRiskAlert).toHaveBeenCalledWith(4));
  });

  it("renders API and unauthorized errors without a blank page", async () => {
    state.api.getRiskOverview.mockRejectedValue(Object.assign(new Error("Not authorized"), { status: 403, hasServerDetail: true }));
    renderPage();
    expect(await screen.findByRole("alert")).toHaveTextContent("Not authorized");
    expect(document.body.textContent.trim()).not.toBe("");
  });
});

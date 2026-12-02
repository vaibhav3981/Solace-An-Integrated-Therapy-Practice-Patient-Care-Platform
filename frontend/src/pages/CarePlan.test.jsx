import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { beforeEach, describe, expect, it, vi } from "vitest";
import CarePlan from "./CarePlan.jsx";

const mocks = vi.hoisted(() => ({
  getPatient: vi.fn(), listExerciseAssignments: vi.fn(), listExercises: vi.fn(), listCarePlanRecommendations: vi.fn(),
  previewCarePlan: vi.fn(), generateCarePlan: vi.fn(), approveCarePlanRecommendation: vi.fn(),
  rejectCarePlanRecommendation: vi.fn(), assignCarePlanRecommendation: vi.fn(), createExerciseAssignment: vi.fn(),
  getCarePlanApproachOptions: vi.fn(), updatePatient: vi.fn(),
}));
vi.mock("../lib/api.js", () => ({ api: mocks }));

const patient = { id: 7, full_name: "Luca Ferri", primary_diagnosis: "ANXIETY", severity: "MODERATE", preferred_approach: "CBT" };
const exercise = { id: 4, title: "Graduated exposure", approach: "CBT", difficulty: 2, is_active: true };
const recommendation = {
  recommendation_id: 12, run_id: 3, patient_id: 7, exercise_id: 4, exercise_title: "Graduated exposure",
  rank: 1, final_score: 0.81, confidence: "MODERATE", status: "PROPOSED",
  components: { personal_response: 0.8, approach_compatibility: 1, completion_tendency: 0.7, difficulty_fit: 0.8, exploration_bonus: 0.3, recency_adjustment: 1 },
  evidence: { same_exercise_trials: 1, same_approach_trials: 3 },
  reason: "Similar CBT exercises have produced positive personal feedback.",
};

function renderPage() {
  return render(<MemoryRouter initialEntries={["/patients/7/care-plan"]}><Routes><Route path="/patients/:id/care-plan" element={<CarePlan />} /></Routes></MemoryRouter>);
}

describe("Therapist adaptive care-plan view", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.getPatient.mockResolvedValue(patient);
    mocks.listExerciseAssignments.mockResolvedValue([]);
    mocks.listExercises.mockResolvedValue([exercise]);
    mocks.listCarePlanRecommendations.mockResolvedValue([]);
    mocks.getCarePlanApproachOptions.mockResolvedValue({ patient_id: 7, preferred_approach: "CBT", target_approaches: [], available_approaches: ["CBT", "DBT"], assigned_therapist_id: 3 });
    mocks.updatePatient.mockResolvedValue(patient);
    mocks.previewCarePlan.mockResolvedValue({ recommendations: [recommendation], candidates_excluded: 2, excluded: [{ exercise_id: 9, exercise_title: "Advanced exposure", reasons: ["Difficulty exceeds current safe progression"] }] });
    mocks.generateCarePlan.mockResolvedValue({ recommendations: [recommendation], candidates_excluded: 2 });
    mocks.approveCarePlanRecommendation.mockResolvedValue({});
    mocks.rejectCarePlanRecommendation.mockResolvedValue({});
    mocks.assignCarePlanRecommendation.mockResolvedValue({});
  });

  it("renders loading and then an explicit empty history state", async () => {
    let resolve;
    mocks.getPatient.mockReturnValue(new Promise((done) => { resolve = done; }));
    renderPage();
    expect(screen.getByText("Loading patient care-plan evidence…")).toBeInTheDocument();
    resolve(patient);
    expect(await screen.findByText("No generated recommendations yet")).toBeInTheDocument();
    expect(screen.getByText(/clinician decision support/)).toBeInTheDocument();
  });

  it("renders recommendations, confidence, explanation, and expandable scores", async () => {
    renderPage(); await screen.findByText("No generated recommendations yet");
    fireEvent.click(screen.getByRole("button", { name: "Preview recommendations" }));
    expect(await screen.findByText("Graduated exposure")).toBeInTheDocument();
    expect(screen.getByText("MODERATE confidence")).toBeInTheDocument();
    expect(screen.getByText(/positive personal feedback/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Show score breakdown" }));
    expect(screen.getByText("personal response")).toBeInTheDocument();
    expect(screen.getByText(/3 same-approach/)).toBeInTheDocument();
    expect(screen.getByText("Eligibility review")).toBeInTheDocument();
    fireEvent.click(screen.getByText(/See exclusions by exercise/));
    expect(screen.getByText("Advanced exposure")).toBeInTheDocument();
  });

  it("persists an explicit therapist-supported secondary approach", async () => {
    renderPage(); await screen.findByText("No generated recommendations yet");
    expect(screen.getByText(/Primary\/preferred approach:/)).toHaveTextContent("CBT");
    fireEvent.click(screen.getByLabelText("DBT"));
    fireEvent.click(screen.getByRole("button", { name: "Save approach choices" }));
    await waitFor(() => expect(mocks.updatePatient).toHaveBeenCalledWith(7, { target_approaches: "DBT" }));
  });

  it("approves a proposed recommendation", async () => {
    mocks.listCarePlanRecommendations.mockResolvedValue([recommendation]);
    renderPage(); await screen.findByText("Graduated exposure");
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(mocks.approveCarePlanRecommendation).toHaveBeenCalledWith(12));
  });

  it("requires and submits a rejection reason", async () => {
    mocks.listCarePlanRecommendations.mockResolvedValue([recommendation]);
    renderPage(); await screen.findByText("Graduated exposure");
    fireEvent.click(screen.getByRole("button", { name: "Reject" }));
    fireEvent.change(screen.getByText("Clinical rejection reason").parentElement.querySelector("textarea"), { target: { value: "Not suitable this week" } });
    fireEvent.click(screen.getByRole("button", { name: "Confirm rejection" }));
    await waitFor(() => expect(mocks.rejectCarePlanRecommendation).toHaveBeenCalledWith(12, "Not suitable this week"));
  });

  it("assigns only from an approved card", async () => {
    mocks.listCarePlanRecommendations.mockResolvedValue([{ ...recommendation, status: "APPROVED" }]);
    renderPage(); await screen.findByText("Graduated exposure");
    expect(screen.queryByRole("button", { name: "Approve" })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Assign exercise" }));
    await waitFor(() => expect(mocks.assignCarePlanRecommendation).toHaveBeenCalledWith(12));
  });

  it("renders API and unauthorized failures without going blank", async () => {
    mocks.getPatient.mockRejectedValue(Object.assign(new Error("You are not authorized to view this care plan"), { status: 403, hasServerDetail: true }));
    renderPage();
    expect(await screen.findByRole("alert")).toHaveTextContent("not authorized");
    expect(document.body.textContent.trim()).not.toBe("");
  });
});

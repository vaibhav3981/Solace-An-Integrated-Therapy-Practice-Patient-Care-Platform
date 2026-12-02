import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import Exercises from "./Exercises.jsx";

const state = vi.hoisted(() => ({
  auth: { user: { patientId: 7 }, isAuthLoading: false },
  api: {
    listExerciseAssignments: vi.fn(), listExercises: vi.fn(),
    startExerciseAssignment: vi.fn(), logExerciseCompletion: vi.fn(),
    listConsent: vi.fn(), createConsent: vi.fn(), updateConsent: vi.fn(),
  },
}));
vi.mock("../auth/AuthContext.jsx", () => ({ useAuth: () => state.auth }));
vi.mock("../lib/api.js", () => ({ api: state.api }));

const exercise = { id: 2, title: "Thought reframing", description: "Write a balanced thought.", approach: "CBT", difficulty: 2 };
const active = { id: 8, patient_id: 7, exercise_id: 2, status: "ASSIGNED", assigned_at: "2026-01-01T10:00:00", selection_reason: "Fits the current CBT plan" };

describe("Patient exercises", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    state.auth = { user: { patientId: 7 }, isAuthLoading: false };
    state.api.listExercises.mockResolvedValue([exercise]);
    state.api.listExerciseAssignments.mockResolvedValue([active]);
    state.api.startExerciseAssignment.mockResolvedValue({});
    state.api.logExerciseCompletion.mockResolvedValue({});
    state.api.listConsent.mockResolvedValue([]);
    state.api.createConsent.mockResolvedValue({});
    state.api.updateConsent.mockResolvedValue({});
  });

  it("renders loading followed by an active assignment and completion form", async () => {
    let resolve;
    state.api.listExerciseAssignments.mockReturnValue(new Promise((done) => { resolve = done; }));
    render(<Exercises />);
    expect(screen.getByText("Loading assigned exercises…")).toBeInTheDocument();
    resolve([active]);
    expect(await screen.findByText("Thought reframing")).toBeInTheDocument();
    expect(screen.getByText(/Fits the current CBT plan/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Complete" }));
    expect(screen.getByText("Exercise feedback")).toBeInTheDocument();
    expect(screen.getByText(/Helpfulness/)).toBeInTheDocument();
  });

  it("shows client validation for invalid mood and requires feedback", async () => {
    render(<Exercises />); await screen.findByText("Thought reframing");
    fireEvent.click(screen.getByRole("button", { name: "Complete" }));
    const inputs = document.querySelectorAll(".feedback-grid input");
    [0, 6, 4, 2].forEach((value, index) => fireEvent.change(inputs[index], { target: { value } }));
    fireEvent.submit(screen.getByText("Save completion").closest("form"));
    expect(screen.getByRole("alert")).toHaveTextContent("Mood before and mood after");
    expect(state.api.logExerciseCompletion).not.toHaveBeenCalled();
    expect(inputs[2]).toBeRequired();
  });

  it("submits complete feedback and reloads persisted completed state", async () => {
    state.api.listExerciseAssignments
      .mockResolvedValueOnce([active])
      .mockResolvedValueOnce([{ ...active, status: "COMPLETED", mood_before: 4, mood_after: 7, helpfulness_rating: 5, perceived_difficulty: 2, feedback_note: "Useful" }]);
    render(<Exercises />); await screen.findByText("Thought reframing");
    fireEvent.click(screen.getByRole("button", { name: "Complete" }));
    const inputs = document.querySelectorAll(".feedback-grid input");
    [4, 7, 5, 2].forEach((value, index) => fireEvent.change(inputs[index], { target: { value } }));
    fireEvent.click(screen.getByRole("button", { name: "Save completion" }));
    await waitFor(() => expect(state.api.logExerciseCompletion).toHaveBeenCalledWith(expect.objectContaining({ assignment_id: 8, mood_before: 4, helpfulness_rating: 5 })));
    expect(await screen.findByText("COMPLETED")).toBeInTheDocument();
    expect(screen.getByText("Mood 4 → 7")).toBeInTheDocument();
  });

  it("renders a persisted skipped state", async () => {
    state.api.listExerciseAssignments.mockResolvedValue([{ ...active, status: "SKIPPED", skip_reason: "Too difficult today" }]);
    render(<Exercises />);
    expect(await screen.findByText("SKIPPED")).toBeInTheDocument();
    expect(screen.getByText(/Too difficult today/)).toBeInTheDocument();
  });

  it("submits the skip workflow", async () => {
    render(<Exercises />); await screen.findByText("Thought reframing");
    fireEvent.click(screen.getByRole("button", { name: "Skip" }));
    fireEvent.change(screen.getByText(/Reason for skipping/).parentElement.querySelector("textarea"), { target: { value: "Not ready" } });
    fireEvent.click(screen.getByRole("button", { name: "Save skipped status" }));
    await waitFor(() => expect(state.api.logExerciseCompletion).toHaveBeenCalledWith(expect.objectContaining({ status: "SKIPPED", skip_reason: "Not ready" })));
  });

  it("grants and withdraws dedicated adaptive-care consent using latest state", async () => {
    state.api.listConsent
      .mockResolvedValueOnce([])
      .mockResolvedValueOnce([{ id: 4, patient_id: 7, consent_type: "adaptive_care_plan", granted: true, granted_at: "2026-08-25T10:00:00" }])
      .mockResolvedValueOnce([{ id: 5, patient_id: 7, consent_type: "adaptive_care_plan", granted: false, granted_at: "2026-08-25T11:00:00" }]);
    render(<Exercises />);
    expect(await screen.findByText("Not granted")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Grant consent" }));
    await waitFor(() => expect(state.api.createConsent).toHaveBeenCalledWith({
      patient_id: 7, consent_type: "adaptive_care_plan", granted: true,
    }));
    expect(await screen.findByText("Consent granted")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Withdraw consent" }));
    await waitFor(() => expect(state.api.updateConsent).toHaveBeenCalledWith(4, { granted: false }));
    expect(await screen.findByText("Consent withdrawn")).toBeInTheDocument();
  });

  it("renders empty and API error states without a blank page", async () => {
    state.api.listExerciseAssignments.mockResolvedValue([]);
    const view = render(<Exercises />);
    expect(await screen.findByText("No exercises assigned")).toBeInTheDocument();
    view.unmount();
    state.api.listExerciseAssignments.mockRejectedValue(Object.assign(new Error("Assignments unavailable"), { status: 500, hasServerDetail: true }));
    render(<Exercises />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Assignments unavailable");
    expect(document.body.textContent.trim()).not.toBe("");
  });
});

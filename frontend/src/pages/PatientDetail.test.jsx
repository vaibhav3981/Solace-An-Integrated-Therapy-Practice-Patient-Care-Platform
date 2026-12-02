import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { beforeEach, describe, expect, it, vi } from "vitest";
import PatientDetail from "./PatientDetail.jsx";

const state = vi.hoisted(() => ({
  auth: { user: { id: 12, role: "THERAPIST", therapistId: 2, fullName: "Dr. Elena Rossi" } },
  api: {
    getPatient: vi.fn(),
    listMoodLogs: vi.fn(),
    listSessionNotes: vi.fn(),
    getIntakeAssessment: vi.fn(),
    reviewIntakeAssessment: vi.fn(),
    createSessionNote: vi.fn(),
    listTherapists: vi.fn(),
    updatePatient: vi.fn(),
  },
}));

vi.mock("../auth/AuthContext.jsx", () => ({ useAuth: () => state.auth }));
vi.mock("../lib/api.js", () => ({ api: state.api }));

const patient = { id: 7, full_name: "Clinical Patient", primary_diagnosis: "DEPRESSION", severity: "MILD", preferred_approach: "CBT", therapist_id: 2 };
const assessment = {
  id: 4,
  patient_id: 7,
  suggested_diagnosis: "DEPRESSION",
  suggested_severity: "MILD",
  suggested_approach: "CBT",
  reviewed: true,
  reviewed_by_user_id: 12,
  reviewed_by_name: "Dr. Elena Rossi",
  reviewed_at: "2026-08-26T12:15:00",
  created_at: "2026-08-20T09:00:00",
  instrument_results: [
    { instrument: "phq9", category: "DEPRESSION", raw_score: 9, max_score: 27, severity_band: "MILD" },
    { instrument: "gad7", category: "ANXIETY", raw_score: 3, max_score: 21, severity_band: null },
  ],
  questionnaire_responses: {
    phq9: [1, 0, 1, 0, 1, 0, 1, 0, 1],
    gad7: [0, 1, 0, 1, 0, 1, 0],
    pc_ptsd5: [0, 0, 0, 0, 0],
    ocd_screen: [0, 0, 0, 0, 0],
    mania_screen: [0, 0, 0, 0, 0],
  },
  reasoning_details: {
    diagnosis_resolution: {
      positive_screens: [
        { instrument: "phq9", category: "DEPRESSION", severity_band: "MILD" },
        { instrument: "mania_screen", category: "BIPOLAR", severity_band: "MILD" },
      ],
      decision: "PHQ-9 had the highest weighted priority.",
    },
    approach_recommendation: { decision: "CBT is the highest-ranked available approach." },
  },
};
const unreviewed = { ...assessment, reviewed: false, reviewed_by_user_id: null, reviewed_by_name: null, reviewed_at: null };

function renderPage() {
  return render(<MemoryRouter initialEntries={["/patients/7"]}><Routes><Route path="/patients/:id" element={<PatientDetail />} /></Routes></MemoryRouter>);
}

describe("Patient Detail screening review workflow", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    state.auth = { user: { id: 12, role: "THERAPIST", therapistId: 2, fullName: "Dr. Elena Rossi" } };
    state.api.getPatient.mockResolvedValue(patient);
    state.api.listMoodLogs.mockResolvedValue([]);
    state.api.listSessionNotes.mockResolvedValue([]);
    state.api.getIntakeAssessment.mockResolvedValue(assessment);
    state.api.reviewIntakeAssessment.mockResolvedValue(assessment);
    state.api.listTherapists.mockResolvedValue([]);
  });

  it("renders scores, confirmed status, suggestions, reasoning, reviewer, and raw answers", async () => {
    renderPage();
    expect(await screen.findByText("Screening Assessment")).toBeInTheDocument();
    expect(screen.getByText("REVIEWED · CONFIRMED")).toBeInTheDocument();
    const screening = screen.getByLabelText("Screening Assessment");
    expect(within(screening).getByText("PHQ-9")).toBeInTheDocument();
    expect(within(screening).getByText("9 / 27")).toBeInTheDocument();
    expect(within(screening).getByText("POSITIVE")).toBeInTheDocument();
    expect(within(screening).getByText("NEGATIVE")).toBeInTheDocument();
    expect(within(screening).getByText(/BIPOLAR \(MILD\)/)).toBeInTheDocument();
    expect(within(screening).getByText(/Reviewed by Dr. Elena Rossi/)).toBeInTheDocument();
    fireEvent.click(within(screening).getByText("View questionnaire responses"));
    expect(within(screening).getByText("Little interest or pleasure in doing things")).toBeInTheDocument();
    expect(within(screening).getAllByText("Several days (1)").length).toBeGreaterThan(0);
  });

  it("shows therapist-specific pending language and both review actions", async () => {
    state.api.getIntakeAssessment.mockResolvedValue(unreviewed);
    renderPage();
    expect(await screen.findByText("AWAITING THERAPIST REVIEW")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Confirm suggestion" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Adjust clinical profile" })).toBeInTheDocument();
    expect(screen.queryByText(/AWAITING CLINICIAN REVIEW/)).not.toBeInTheDocument();
  });

  it("confirms the suggestion through the existing empty review payload", async () => {
    state.api.getIntakeAssessment
      .mockResolvedValueOnce(unreviewed)
      .mockResolvedValueOnce(assessment);
    renderPage();
    fireEvent.click(await screen.findByRole("button", { name: "Confirm suggestion" }));
    const dialog = screen.getByRole("dialog", { name: "Confirm screening profile?" });
    expect(dialog).toHaveFocus();
    fireEvent.click(within(dialog).getByRole("button", { name: "Confirm" }));
    await waitFor(() => expect(state.api.reviewIntakeAssessment).toHaveBeenCalledWith(7, {}));
    expect(await screen.findByText("REVIEWED · CONFIRMED")).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("confirmed and marked as reviewed");
  });

  it("opens the adjustment dialog and submits supported enum values", async () => {
    const adjustedPatient = { ...patient, primary_diagnosis: "ANXIETY", severity: "MODERATE", preferred_approach: "DBT" };
    state.api.getIntakeAssessment
      .mockResolvedValueOnce(unreviewed)
      .mockResolvedValueOnce(assessment);
    state.api.getPatient
      .mockResolvedValueOnce(patient)
      .mockResolvedValueOnce(adjustedPatient);
    renderPage();
    fireEvent.click(await screen.findByRole("button", { name: "Adjust clinical profile" }));
    expect(screen.getByRole("dialog", { name: "Adjust clinical profile" })).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Clinical category"), { target: { value: "ANXIETY" } });
    fireEvent.change(screen.getByLabelText("Severity"), { target: { value: "MODERATE" } });
    fireEvent.change(screen.getByLabelText("Therapy approach"), { target: { value: "DBT" } });
    fireEvent.click(screen.getByRole("button", { name: "Confirm adjustment" }));
    await waitFor(() => expect(state.api.reviewIntakeAssessment).toHaveBeenCalledWith(7, {
      primary_diagnosis: "ANXIETY",
      severity: "MODERATE",
      preferred_approach: "DBT",
    }));
    expect(await screen.findByText("REVIEWED · ADJUSTED")).toBeInTheDocument();
    const screening = screen.getByLabelText("Screening Assessment");
    expect(within(screening).getByText(/Primary category: DEPRESSION · Severity: MILD · Suggested approach: CBT/)).toBeInTheDocument();
    expect(within(screening).getByText(/Primary category: ANXIETY · Severity: MODERATE · Therapy approach: DBT/)).toBeInTheDocument();
  });

  it("keeps the review dialog open and assessment pending after an API failure", async () => {
    state.api.getIntakeAssessment.mockResolvedValue(unreviewed);
    state.api.reviewIntakeAssessment.mockRejectedValue(new Error("Review service unavailable"));
    renderPage();
    fireEvent.click(await screen.findByRole("button", { name: "Confirm suggestion" }));
    fireEvent.click(screen.getByRole("button", { name: "Confirm" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Review service unavailable");
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    expect(screen.getByText("AWAITING THERAPIST REVIEW")).toBeInTheDocument();
  });

  it("returns focus to the trigger when Escape closes a review dialog", async () => {
    state.api.getIntakeAssessment.mockResolvedValue(unreviewed);
    renderPage();
    const trigger = await screen.findByRole("button", { name: "Adjust clinical profile" });
    fireEvent.click(trigger);
    fireEvent.keyDown(document, { key: "Escape" });
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    await waitFor(() => expect(trigger).toHaveFocus());
  });

  it("keeps Admin read-only and names the assigned therapist", async () => {
    state.auth = { user: { id: 1, role: "ADMIN", therapistId: null, fullName: "Ava Admin" } };
    state.api.getIntakeAssessment.mockResolvedValue(unreviewed);
    state.api.listTherapists.mockResolvedValue([{ id: 2, full_name: "Dr. Elena Rossi" }]);
    renderPage();
    expect(await screen.findByText("AWAITING THERAPIST REVIEW")).toBeInTheDocument();
    expect(screen.getByText("Awaiting review by Dr. Elena Rossi.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Confirm suggestion" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Adjust clinical profile" })).not.toBeInTheDocument();
  });

  it("shows therapist assignment status for an unassigned patient in Admin view", async () => {
    state.auth = { user: { id: 1, role: "ADMIN", therapistId: null, fullName: "Ava Admin" } };
    state.api.getPatient.mockResolvedValue({ ...patient, therapist_id: null });
    state.api.getIntakeAssessment.mockResolvedValue(unreviewed);
    renderPage();
    expect(await screen.findByText("AWAITING THERAPIST ASSIGNMENT")).toBeInTheDocument();
    expect(screen.getByText(/Assign a therapist before clinical screening review/)).toBeInTheDocument();
  });

  it("never exposes therapist review controls to a patient role", async () => {
    state.auth = { user: { id: 20, role: "PATIENT", patientId: 7, fullName: "Clinical Patient" } };
    state.api.getIntakeAssessment.mockResolvedValue(unreviewed);
    renderPage();
    expect(await screen.findByText("SCREENING PENDING")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Confirm suggestion" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Adjust clinical profile" })).not.toBeInTheDocument();
  });

  it("keeps the patient record usable when intake is missing or fails", async () => {
    state.api.getIntakeAssessment.mockRejectedValueOnce(Object.assign(new Error("No intake assessment on file"), { status: 404 }));
    const first = renderPage();
    expect(await screen.findByText("No intake screening on file")).toBeInTheDocument();
    expect(screen.getByText("Session notes")).toBeInTheDocument();
    first.unmount();

    state.api.getIntakeAssessment.mockRejectedValueOnce(Object.assign(new Error("Intake unavailable"), { status: 500 }));
    renderPage();
    expect(await screen.findByRole("alert")).toHaveTextContent("Intake unavailable");
    expect(screen.getByText("Session notes")).toBeInTheDocument();
  });

  it("lets the assigned therapist toggle clinical group-therapy suitability", async () => {
    state.api.getPatient.mockResolvedValue({ ...patient, group_therapy_suitable: false });
    state.api.updatePatient.mockResolvedValue({ ...patient, group_therapy_suitable: true });
    renderPage();
    const toggle = await screen.findByRole("checkbox", { name: "Clinically suitable for group therapy" });
    expect(screen.getByText("Clinician decision")).toBeInTheDocument();
    expect(toggle).not.toBeChecked();
    fireEvent.click(toggle);
    await waitFor(() => expect(state.api.updatePatient).toHaveBeenCalledWith(7, { group_therapy_suitable: true }));
    expect(await screen.findByRole("status")).toHaveTextContent("Marked clinically suitable for group therapy.");
    expect(screen.getByRole("checkbox", { name: "Clinically suitable for group therapy" })).toBeChecked();
  });

  it("does not show the suitability toggle to admins on this view", async () => {
    state.auth = { user: { id: 1, role: "ADMIN", fullName: "Admin" } };
    renderPage();
    expect(await screen.findByText("Screening Assessment")).toBeInTheDocument();
    expect(screen.queryByRole("checkbox", { name: "Clinically suitable for group therapy" })).not.toBeInTheDocument();
  });
});

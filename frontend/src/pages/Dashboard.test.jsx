import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { beforeEach, describe, expect, it, vi } from "vitest";
import Dashboard from "./Dashboard.jsx";

const state = vi.hoisted(() => ({
  auth: { user: { role: "PATIENT", patientId: 7, fullName: "Pat Example" }, isAuthLoading: false },
  api: {
    listAppointments: vi.fn(), listPatients: vi.fn(), listTherapists: vi.fn(),
    listConsent: vi.fn(), createConsent: vi.fn(), updateConsent: vi.fn(),
    listAvailabilitySets: vi.fn(), getMyAvailability: vi.fn(), updateMyAvailabilitySets: vi.fn(),
  },
}));
vi.mock("../auth/AuthContext.jsx", () => ({ useAuth: () => state.auth }));
vi.mock("../lib/api.js", () => ({ api: state.api }));
vi.mock("../components/TopBar.jsx", () => ({ default: ({ title }) => <h1>{title}</h1> }));

const availabilitySets = [
  { key: "MON_WED_FRI", label: "Mon, Wed, Fri at 17:00", slots: ["MON_17:00", "WED_17:00", "FRI_17:00"] },
  { key: "MON_TUE_WED", label: "Mon, Tue, Wed at 17:00", slots: ["MON_17:00", "TUE_17:00", "WED_17:00"] },
  { key: "TUE_THU_SAT", label: "Tue, Thu, Sat at 17:00", slots: ["TUE_17:00", "THU_17:00", "SAT_17:00"] },
  { key: "SAT_SUN", label: "Sat, Sun at 10:00", slots: ["SAT_10:00", "SUN_10:00"] },
];

const renderDashboard = () => render(<MemoryRouter><Dashboard /></MemoryRouter>);

describe("Patient group therapy consent card", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    state.auth = { user: { role: "PATIENT", patientId: 7, fullName: "Pat Example" }, isAuthLoading: false };
    state.api.listAppointments.mockResolvedValue([]);
    state.api.listPatients.mockResolvedValue([]);
    state.api.listTherapists.mockResolvedValue([]);
    state.api.listConsent.mockResolvedValue([]);
    state.api.createConsent.mockResolvedValue({});
    state.api.updateConsent.mockResolvedValue({});
    state.api.listAvailabilitySets.mockResolvedValue(availabilitySets);
    state.api.getMyAvailability.mockResolvedValue({ availability_sets: [], slots: [] });
    state.api.updateMyAvailabilitySets.mockResolvedValue({ availability_sets: ["SAT_SUN"], slots: ["SAT_10:00", "SUN_10:00"] });
  });

  it("grants group therapy consent", async () => {
    state.api.listConsent
      .mockResolvedValueOnce([{ id: 2, patient_id: 7, consent_type: "adaptive_care_plan", granted: true, granted_at: "2026-08-25T09:00:00" }])
      .mockResolvedValueOnce([{ id: 3, patient_id: 7, consent_type: "group_therapy", granted: true, granted_at: "2026-08-25T10:00:00" }]);
    renderDashboard();
    expect(await screen.findByText("Not granted")).toBeInTheDocument();
    expect(screen.getByText(/Suitability and final group placement remain clinician decisions/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Opt in to group therapy" }));
    await waitFor(() => expect(state.api.createConsent).toHaveBeenCalledWith({
      patient_id: 7, consent_type: "group_therapy", granted: true,
    }));
    expect(await screen.findByText("Consent granted")).toBeInTheDocument();
    expect(within(screen.getByRole("region", { name: "Group therapy participation" })).getByRole("status")).toHaveTextContent("opted in to group therapy");
    expect(screen.getByRole("button", { name: "Withdraw consent" })).toBeInTheDocument();
  });

  it("withdraws the latest group therapy consent record", async () => {
    const older = { id: 4, patient_id: 7, consent_type: "group_therapy", granted: false, granted_at: "2026-08-25T10:00:00" };
    const tiedLower = { id: 5, patient_id: 7, consent_type: "group_therapy", granted: false, granted_at: "2026-08-26T10:00:00" };
    const latest = { id: 6, patient_id: 7, consent_type: "group_therapy", granted: true, granted_at: "2026-08-26T10:00:00" };
    state.api.listConsent
      .mockResolvedValueOnce([older, tiedLower, latest])
      .mockResolvedValueOnce([older, tiedLower, { ...latest, granted: false }]);
    renderDashboard();
    expect(await screen.findByText("Consent granted")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Withdraw consent" }));
    await waitFor(() => expect(state.api.updateConsent).toHaveBeenCalledWith(6, { granted: false }));
    expect(await screen.findByText("Consent withdrawn")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Opt in to group therapy" })).toBeInTheDocument();
    expect(state.api.createConsent).not.toHaveBeenCalled();
  });

  it.each(["THERAPIST", "ADMIN"])("does not render the card for %s", async (role) => {
    state.auth = { user: { role, fullName: "Staff Member" }, isAuthLoading: false };
    renderDashboard();
    await waitFor(() => expect(state.api.listAppointments).toHaveBeenCalled());
    expect(screen.queryByText("Group therapy participation")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Opt in to group therapy" })).not.toBeInTheDocument();
    expect(state.api.listConsent).not.toHaveBeenCalled();
    expect(screen.queryByText("My weekly availability")).not.toBeInTheDocument();
    expect(state.api.listAvailabilitySets).not.toHaveBeenCalled();
  });
});

describe("Patient weekly availability card", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    state.auth = { user: { role: "PATIENT", patientId: 7, fullName: "Pat Example" }, isAuthLoading: false };
    state.api.listAppointments.mockResolvedValue([]);
    state.api.listConsent.mockResolvedValue([]);
    state.api.listAvailabilitySets.mockResolvedValue(availabilitySets);
    state.api.getMyAvailability.mockResolvedValue({
      availability_sets: ["MON_WED_FRI", "SAT_SUN"],
      slots: ["MON_17:00", "WED_17:00", "FRI_17:00", "SAT_10:00", "SUN_10:00"],
    });
    state.api.updateMyAvailabilitySets.mockResolvedValue({
      availability_sets: ["MON_WED_FRI", "TUE_THU_SAT"],
      slots: ["MON_17:00", "TUE_17:00", "WED_17:00", "THU_17:00", "FRI_17:00", "SAT_17:00"],
    });
  });

  it("renders a checkbox per fetched set and preselects the patient's current sets", async () => {
    renderDashboard();
    const card = await screen.findByRole("form", { name: "My weekly availability" });
    const group = within(card).getByRole("group", { name: "Availability" });
    await waitFor(() => expect(within(group).getAllByRole("checkbox")).toHaveLength(4));
    expect(within(group).getAllByRole("checkbox").map((box) => box.value)).toEqual(["MON_WED_FRI", "MON_TUE_WED", "TUE_THU_SAT", "SAT_SUN"]);
    await waitFor(() => expect(within(group).getByRole("checkbox", { name: "Mon, Wed, Fri at 17:00" })).toBeChecked());
    expect(within(group).getByRole("checkbox", { name: "Sat, Sun at 10:00" })).toBeChecked();
    expect(within(group).getByRole("checkbox", { name: "Mon, Tue, Wed at 17:00" })).not.toBeChecked();
    expect(within(card).getByText("Mon, Wed, Fri at 17:00; Sat, Sun at 10:00", { selector: "strong" })).toBeInTheDocument();
    expect(within(card).getByRole("button", { name: "Save availability" })).toBeDisabled();
  });

  it("submits every checked key and disables save when nothing is checked", async () => {
    renderDashboard();
    const card = await screen.findByRole("form", { name: "My weekly availability" });
    const saturday = await within(card).findByRole("checkbox", { name: "Sat, Sun at 10:00" });
    await waitFor(() => expect(saturday).toBeChecked());
    const save = within(card).getByRole("button", { name: "Save availability" });

    fireEvent.click(saturday);
    fireEvent.click(within(card).getByRole("checkbox", { name: "Mon, Wed, Fri at 17:00" }));
    expect(save).toBeDisabled();

    fireEvent.click(within(card).getByRole("checkbox", { name: "Tue, Thu, Sat at 17:00" }));
    fireEvent.click(within(card).getByRole("checkbox", { name: "Mon, Wed, Fri at 17:00" }));
    expect(save).toBeEnabled();
    fireEvent.click(save);
    await waitFor(() => expect(state.api.updateMyAvailabilitySets).toHaveBeenCalledWith(["MON_WED_FRI", "TUE_THU_SAT"]));
    expect(await within(card).findByRole("status")).toHaveTextContent("Your weekly availability was saved.");
    expect(within(card).getByText("Mon, Wed, Fri at 17:00; Tue, Thu, Sat at 17:00", { selector: "strong" })).toBeInTheDocument();
    expect(within(card).getByRole("checkbox", { name: "Sat, Sun at 10:00" })).not.toBeChecked();
    expect(save).toBeDisabled();
  });
});

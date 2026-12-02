import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { CohortFormation, cohortPreviewPayload, groupArtwork } from "./Groups.jsx";

const state = vi.hoisted(() => ({
  api: { listAvailabilitySets: vi.fn(), previewCohorts: vi.fn(), runCohortFormation: vi.fn() },
}));
vi.mock("../auth/AuthContext.jsx", () => ({ useAuth: () => ({ user: { role: "ADMIN" } }) }));
vi.mock("../lib/api.js", () => ({ api: state.api }));

const availabilitySets = [
  { key: "MON_WED_FRI", label: "Mon, Wed, Fri at 17:00", slots: ["MON_17:00", "WED_17:00", "FRI_17:00"] },
  { key: "MON_TUE_WED", label: "Mon, Tue, Wed at 17:00", slots: ["MON_17:00", "TUE_17:00", "WED_17:00"] },
  { key: "TUE_THU_SAT", label: "Tue, Thu, Sat at 17:00", slots: ["TUE_17:00", "THU_17:00", "SAT_17:00"] },
  { key: "SAT_SUN", label: "Sat, Sun at 10:00", slots: ["SAT_10:00", "SUN_10:00"] },
];
const emptyPreview = { run_id: 3, proposals: [], unmatched: [], overall_quality_score: 0 };

describe("diagnosis-aware Solace group artwork", () => {
  it("maps supported diagnoses to their supplied artwork", () => {
    expect(groupArtwork("ANXIETY")).toBe("/assets/solace/groups/group-anxiety.svg");
    expect(groupArtwork("DEPRESSION")).toBe("/assets/solace/groups/group-depression.svg");
    expect(groupArtwork("OCD")).toBe("/assets/solace/groups/group-ocd.svg");
  });

  it("uses the generic illustration for every other focus", () => {
    expect(groupArtwork("TRAUMA_PTSD")).toBe("/assets/solace/groups/group-generic.svg");
    expect(groupArtwork(null)).toBe("/assets/solace/groups/group-generic.svg");
  });
});

describe("cohort preview availability control", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    state.api.listAvailabilitySets.mockResolvedValue(availabilitySets);
    state.api.previewCohorts.mockResolvedValue(emptyPreview);
  });

  it("keeps numeric fields numeric and the availability key a string", () => {
    expect(cohortPreviewPayload({ minimum_group_size: "3", maximum_group_size: "6", allowed_severity_distance: "0", max_therapist_groups: 4, required_availability_set: "SAT_SUN" }))
      .toEqual({ minimum_group_size: 3, maximum_group_size: 6, allowed_severity_distance: 0, max_therapist_groups: 4, required_availability_set: "SAT_SUN" });
    expect(cohortPreviewPayload({ minimum_group_size: 2, maximum_group_size: 8, allowed_severity_distance: 1, max_therapist_groups: 4, required_availability_set: "" }))
      .not.toHaveProperty("required_availability_set");
  });

  it("renders sets from the API and submits the selected set with the preview", async () => {
    render(<CohortFormation onCommitted={vi.fn()} />);
    const select = screen.getByLabelText("Availability");
    expect(await within(select).findByRole("option", { name: "Sat, Sun at 10:00" })).toBeInTheDocument();
    expect(within(select).getAllByRole("option").map((option) => option.value)).toEqual(["", "MON_WED_FRI", "MON_TUE_WED", "TUE_THU_SAT", "SAT_SUN"]);

    fireEvent.click(screen.getByRole("button", { name: "Preview cohorts" }));
    await waitFor(() => expect(state.api.previewCohorts).toHaveBeenLastCalledWith({ minimum_group_size: 2, maximum_group_size: 8, allowed_severity_distance: 1, max_therapist_groups: 4 }));

    fireEvent.change(select, { target: { value: "TUE_THU_SAT" } });
    fireEvent.click(await screen.findByRole("button", { name: "Preview cohorts" }));
    await waitFor(() => expect(state.api.previewCohorts).toHaveBeenLastCalledWith({ minimum_group_size: 2, maximum_group_size: 8, allowed_severity_distance: 1, max_therapist_groups: 4, required_availability_set: "TUE_THU_SAT" }));
  });
});

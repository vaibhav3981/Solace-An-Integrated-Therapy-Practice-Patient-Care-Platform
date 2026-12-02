import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { beforeEach, describe, expect, it, vi } from "vitest";
import Therapists from "./Therapists.jsx";

const mocks = vi.hoisted(() => ({
  listTherapists: vi.fn(),
  updateTherapist: vi.fn(),
  deleteTherapist: vi.fn(),
}));

vi.mock("../lib/api.js", () => ({ api: mocks }));

function renderPage() {
  return render(<MemoryRouter><Therapists /></MemoryRouter>);
}

describe("Therapists page blank-screen regressions", () => {
  beforeEach(() => vi.clearAllMocks());

  it("renders an initial admin loading state", () => {
    mocks.listTherapists.mockReturnValue(new Promise(() => {}));
    renderPage();
    expect(screen.getByText("Loading therapist roster…")).toBeInTheDocument();
    expect(document.body.textContent.trim()).not.toBe("");
  });

  it("renders the admin roster and tolerates null specialties", async () => {
    mocks.listTherapists.mockResolvedValue([
      { id: 1, full_name: "Dr. Ada", email: "ada@test.local", specialties: null, approaches: "CBT, ACT", max_caseload: 12, current_caseload: 3, weekly_availability: '["MON_10:00"]' },
    ]);
    renderPage();
    expect(await screen.findByText("Dr. Ada")).toBeInTheDocument();
    expect(screen.getByText("3 / 12")).toBeInTheDocument();
    expect(screen.getByText("MON_10:00")).toBeInTheDocument();
    expect(document.body.textContent.trim()).not.toBe("");
  });

  it("renders an explicit empty roster", async () => {
    mocks.listTherapists.mockResolvedValue([]);
    renderPage();
    expect(await screen.findByText("No therapist profiles yet")).toBeInTheDocument();
  });

  it("renders API failure and supports retry", async () => {
    mocks.listTherapists.mockRejectedValueOnce(Object.assign(new Error("Roster unavailable"), { status: 500, hasServerDetail: true }));
    mocks.listTherapists.mockResolvedValueOnce([]);
    renderPage();
    expect(await screen.findByRole("alert")).toHaveTextContent("Roster unavailable");
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByText("No therapist profiles yet")).toBeInTheDocument();
  });
});

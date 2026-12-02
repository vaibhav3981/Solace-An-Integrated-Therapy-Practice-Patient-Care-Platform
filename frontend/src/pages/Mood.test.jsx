import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import Mood from "./Mood.jsx";

const state = vi.hoisted(() => ({
  auth: { user: { patientId: 7 }, isAuthLoading: false },
  api: { listMoodLogs: vi.fn(), createMoodLog: vi.fn() },
}));

vi.mock("../auth/AuthContext.jsx", () => ({ useAuth: () => state.auth }));
vi.mock("../lib/api.js", () => ({ api: state.api }));

const entry = (id, score, timestamp, note = null) => ({ id, patient_id: 7, mood_score: score, logged_at: timestamp, note });

describe("Mood page blank-screen regressions", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    state.auth = { user: { patientId: 7 }, isAuthLoading: false };
    state.api.createMoodLog.mockResolvedValue({});
  });

  it("renders authentication loading before requesting history", () => {
    state.auth = { user: { patientId: 7 }, isAuthLoading: true };
    render(<Mood />);
    expect(screen.getByText("Checking your patient account…")).toBeInTheDocument();
    expect(state.api.listMoodLogs).not.toHaveBeenCalled();
  });

  it("renders mood-history loading and then the empty state", async () => {
    let resolve;
    state.api.listMoodLogs.mockReturnValue(new Promise((done) => { resolve = done; }));
    render(<Mood />);
    expect(screen.getByText("Loading mood history…")).toBeInTheDocument();
    resolve([]);
    expect(await screen.findByText("No mood history yet")).toBeInTheDocument();
    expect(document.body.textContent.trim()).not.toBe("");
    expect(screen.getByText("0 / 2 check-ins today")).toBeInTheDocument();
  });

  it("shows one of two UTC check-ins used while keeping the form available", async () => {
    state.api.listMoodLogs.mockResolvedValue([
      entry(1, 6, `${new Date().toISOString().slice(0, 10)}T08:00:00`, "Morning"),
    ]);
    render(<Mood />);
    expect(await screen.findByText("1 / 2 check-ins today")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Log mood" })).toBeEnabled();
  });

  it("disables every submission control after two UTC-day check-ins", async () => {
    const today = new Date().toISOString().slice(0, 10);
    state.api.listMoodLogs.mockResolvedValue([
      entry(1, 6, `${today}T08:00:00`, "Morning"),
      entry(2, 7, `${today}T18:00:00`, "Evening"),
    ]);
    render(<Mood />);
    expect(await screen.findByText("2 / 2 check-ins today")).toBeInTheDocument();
    expect(screen.getByText(/Come back tomorrow/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /GoodPretty good overall/ })).toBeDisabled();
    expect(screen.getByLabelText(/Journal note/)).toBeDisabled();
    expect(screen.getByRole("button", { name: "Daily check-ins complete" })).toBeDisabled();
  });

  it("renders one mood entry without a chart failure", async () => {
    state.api.listMoodLogs.mockResolvedValue([entry(1, "6", "2026-01-01T09:00:00", "Steady")]);
    render(<Mood />);
    expect(await screen.findByText("Steady")).toBeInTheDocument();
    expect(screen.getByText(/Mood trend from 6 to 6/)).toBeInTheDocument();
    expect(document.querySelector(".chart-axis-labels.single span")).toHaveStyle({ left: "50%" });
  });

  it("normalizes and renders multiple entries chronologically", async () => {
    state.api.listMoodLogs.mockResolvedValue([
      entry(2, 8, "2026-01-02T09:00:00", "Second"),
      entry(1, 4, "2026-01-01T09:00:00", "First"),
    ]);
    render(<Mood />);
    await screen.findByText("First");
    const rows = within(screen.getByRole("table")).getAllByRole("row").slice(1);
    expect(rows[0]).toHaveTextContent("First");
    expect(rows[1]).toHaveTextContent("Second");
    expect(screen.getByText("6.0")).toBeInTheDocument();
    expect(screen.getByText("+4")).toBeInTheDocument();
    expect(document.querySelector(".chart-axis-labels .first")).toHaveStyle({ left: "3.125%" });
    expect(document.querySelector(".chart-axis-labels .last")).toHaveStyle({ left: "96.875%" });
  });

  it("shows validation feedback for an invalid score", async () => {
    state.api.listMoodLogs.mockResolvedValue([]);
    render(<Mood />);
    await screen.findByText("No mood history yet");
    fireEvent.change(screen.getByLabelText(/Mood score/), { target: { value: "0" } });
    fireEvent.submit(screen.getByRole("button", { name: "Log mood" }).closest("form"));
    expect(screen.getByRole("alert")).toHaveTextContent("whole number from 1 to 10");
    expect(state.api.createMoodLog).not.toHaveBeenCalled();
  });

  it("uses the illustrated mood choices to submit a real numeric check-in", async () => {
    state.api.listMoodLogs.mockResolvedValue([]);
    render(<Mood />);
    await screen.findByText("No mood history yet");
    const good = screen.getByRole("button", { name: /GoodPretty good overall/ });
    expect(good.querySelector("img")).toHaveAttribute("src", "/assets/solace/moods/mood-good.svg");
    fireEvent.click(good);
    fireEvent.change(screen.getByLabelText(/Journal note/), { target: { value: "A steady day" } });
    fireEvent.click(screen.getByRole("button", { name: "Log mood" }));
    await waitFor(() => expect(state.api.createMoodLog).toHaveBeenCalledWith({ mood_score: 7, note: "A steady day" }));
  });

  it("handles a server-side 409 race and refreshes the daily count", async () => {
    const today = new Date().toISOString().slice(0, 10);
    state.api.listMoodLogs
      .mockResolvedValueOnce([])
      .mockResolvedValueOnce([
        entry(1, 5, `${today}T08:00:00`),
        entry(2, 6, `${today}T09:00:00`),
      ]);
    state.api.createMoodLog.mockRejectedValue(
      Object.assign(new Error("Already completed"), { status: 409, hasServerDetail: true }),
    );
    render(<Mood />);
    await screen.findByText("No mood history yet");
    fireEvent.click(screen.getByRole("button", { name: "Log mood" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("check in again tomorrow");
    expect(await screen.findByText("2 / 2 check-ins today")).toBeInTheDocument();
    expect(state.api.listMoodLogs).toHaveBeenCalledTimes(2);
  });

  it("renders an API error panel", async () => {
    state.api.listMoodLogs.mockRejectedValue(Object.assign(new Error("History unavailable"), { status: 500, hasServerDetail: true }));
    render(<Mood />);
    expect(await screen.findByRole("alert")).toHaveTextContent("History unavailable");
  });

  it("renders a safe linkage error when patient identity is missing", async () => {
    state.auth = { user: { patientId: null }, isAuthLoading: false };
    render(<Mood />);
    expect(await screen.findByRole("alert")).toHaveTextContent("not linked to a clinical profile");
    expect(state.api.listMoodLogs).not.toHaveBeenCalled();
    expect(document.body.textContent.trim()).not.toBe("");
  });
});

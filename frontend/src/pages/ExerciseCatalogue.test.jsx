import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import ExerciseCatalogue from "./ExerciseCatalogue.jsx";

const mocks = vi.hoisted(() => ({ listExercises: vi.fn(), createExercise: vi.fn(), updateExercise: vi.fn() }));
vi.mock("../lib/api.js", () => ({ api: mocks }));

describe("Admin exercise catalogue", () => {
  beforeEach(() => { vi.clearAllMocks(); mocks.createExercise.mockResolvedValue({}); mocks.updateExercise.mockResolvedValue({}); });

  it("renders legacy exercises with missing optional fields and inactive status", async () => {
    mocks.listExercises.mockResolvedValue([
      { id: 1, title: "Legacy exercise", description: "Existing", approach: "CBT", difficulty: 2 },
      { id: 2, title: "Paused exercise", description: "Paused", approach: "DBT", difficulty: 3, is_active: false, supported_diagnoses: ["ANXIETY"] },
    ]);
    render(<ExerciseCatalogue />);
    expect(await screen.findByText("Legacy exercise")).toBeInTheDocument();
    expect(screen.getByText("Inactive")).toBeInTheDocument();
    expect(screen.getByText("ANXIETY")).toBeInTheDocument();
  });

  it("validates create-form difficulty before calling the API", async () => {
    mocks.listExercises.mockResolvedValue([]);
    render(<ExerciseCatalogue />); await screen.findByText("No exercises configured");
    fireEvent.click(screen.getByRole("button", { name: "+ Add exercise" }));
    const difficulty = screen.getByText("Difficulty (1–5)").parentElement.querySelector("input");
    fireEvent.change(difficulty, { target: { value: "8" } });
    fireEvent.submit(screen.getByRole("button", { name: "Save exercise" }).closest("form"));
    expect(screen.getByRole("alert")).toHaveTextContent("whole number from 1 to 5");
    expect(mocks.createExercise).not.toHaveBeenCalled();
  });

  it("edit safely normalizes comma-separated configuration", async () => {
    mocks.listExercises.mockResolvedValue([{ id: 1, title: "Configured", description: "Text", approach: "CBT", difficulty: 2, supported_diagnoses: "ANXIETY,DEPRESSION", is_active: true }]);
    render(<ExerciseCatalogue />); await screen.findByText("Configured");
    fireEvent.click(screen.getByRole("button", { name: "Edit" }));
    const checks = document.querySelectorAll('.checkbox-grid input[type="checkbox"]');
    expect(checks[0]).toBeChecked();
    expect(checks[1]).toBeChecked();
    fireEvent.click(screen.getByRole("button", { name: "Save exercise" }));
    await waitFor(() => expect(mocks.updateExercise).toHaveBeenCalledWith(1, expect.objectContaining({ supported_diagnoses: "ANXIETY,DEPRESSION" })));
  });
});

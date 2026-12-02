import { render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import AppErrorBoundary from "./AppErrorBoundary.jsx";

function BrokenPage() {
  throw new Error("Sensitive render detail");
}

it("contains authenticated page rendering failures", () => {
  vi.spyOn(console, "error").mockImplementation(() => {});
  render(<AppErrorBoundary><BrokenPage /></AppErrorBoundary>);
  expect(screen.getByText("Something went wrong")).toBeInTheDocument();
  expect(screen.queryByText("Sensitive render detail")).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
});

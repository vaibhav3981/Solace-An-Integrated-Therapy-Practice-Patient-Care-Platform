import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { beforeEach, describe, expect, it, vi } from "vitest";
import Sidebar from "./Sidebar.jsx";

const state = vi.hoisted(() => ({ auth: { user: { role: "ADMIN", fullName: "Ava Admin" }, logout: vi.fn() } }));
vi.mock("../auth/AuthContext.jsx", () => ({ useAuth: () => state.auth }));

describe("Solace role navigation", () => {
  beforeEach(() => { vi.clearAllMocks(); state.auth = { user: { role: "ADMIN", fullName: "Ava Admin" }, logout: vi.fn() }; });

  it("renders the live Solace brand and full admin navigation", () => {
    render(<MemoryRouter><Sidebar /></MemoryRouter>);
    expect(screen.getByLabelText("Solace — Mind. Balance. Thrive.")).toBeInTheDocument();
    expect(screen.getByText("Mind. Balance. Thrive.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Smart matching/ })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Risk monitoring/ })).toBeInTheDocument();
  });

  it("keeps patient navigation clinically restricted", () => {
    state.auth = { user: { role: "PATIENT", fullName: "Luca Ferri" }, logout: vi.fn() };
    render(<MemoryRouter><Sidebar /></MemoryRouter>);
    expect(screen.getByRole("link", { name: /My mood/ })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /Risk monitoring/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /Smart matching/ })).not.toBeInTheDocument();
  });
});

import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { describe, expect, it, vi } from "vitest";
import Login from "./Login.jsx";

vi.mock("../auth/AuthContext.jsx", () => ({
  useAuth: () => ({ isAuthenticated: false, login: vi.fn() }),
}));

describe("Solace login composition", () => {
  it("keeps the approved copy and separate copy/mascot layout regions", () => {
    render(<MemoryRouter><Login /></MemoryRouter>);
    expect(screen.getAllByText("Mind. Balance. Thrive.")).toHaveLength(2);
    expect(screen.getByText("A calmer place", { exact: false })).toBeInTheDocument();
    expect(screen.getByText("A calmer space to understand progress, stay connected to care, and take the next step at your own pace.")).toBeInTheDocument();
    const aside = document.querySelector(".login-aside");
    expect(aside.querySelector(":scope > .login-aside-copy")).toBeInTheDocument();
    expect(aside.querySelector(":scope > .login-mascot")).toBeInTheDocument();
  });
});

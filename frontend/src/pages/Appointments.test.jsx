import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import Appointments from "./Appointments.jsx";

const state = vi.hoisted(() => ({
  auth: { user: { role: "PATIENT", patientId: 7 } },
  api: { listAppointments: vi.fn() },
}));

vi.mock("../auth/AuthContext.jsx", () => ({ useAuth: () => state.auth }));
vi.mock("../lib/api.js", () => ({ api: state.api }));

describe("Appointment video-session action", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    state.api.listAppointments.mockResolvedValue([
      {
        id: 1,
        patient_id: 7,
        therapist_id: 2,
        scheduled_at: "2030-01-15T10:00:00Z",
        status: "SCHEDULED",
        video_call_url: "https://meet.jit.si/Solace-12345678-1234-4234-8234-123456789abc",
      },
      {
        id: 2,
        patient_id: 7,
        therapist_id: 2,
        scheduled_at: "2030-01-16T10:00:00Z",
        status: "SCHEDULED",
        video_call_url: "   ",
      },
    ]);
  });

  it("renders a safe Join Session link only for a non-empty meeting URL", async () => {
    render(<Appointments />);
    const link = await screen.findByRole("link", { name: "Join Session" });
    expect(link).toHaveAttribute(
      "href",
      "https://meet.jit.si/Solace-12345678-1234-4234-8234-123456789abc",
    );
    expect(link).toHaveAttribute("target", "_blank");
    expect(link).toHaveAttribute("rel", "noreferrer");
    expect(screen.getAllByRole("link", { name: "Join Session" })).toHaveLength(1);
  });
});

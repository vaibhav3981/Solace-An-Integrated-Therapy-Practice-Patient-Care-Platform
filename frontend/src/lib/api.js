const BASE = "/api";
export const AUTH_STORAGE_KEY = "mindpath.auth";
import { formatApiError } from "./errors.js";

function storedToken() {
  try {
    return JSON.parse(localStorage.getItem(AUTH_STORAGE_KEY))?.access_token || null;
  } catch {
    return null;
  }
}

async function request(path, options = {}) {
  const headers = new Headers(options.headers || {});
  const token = storedToken();

  if (token) headers.set("Authorization", `Bearer ${token}`);
  if (options.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  let res;
  try {
    res = await fetch(`${BASE}${path}`, { ...options, headers });
  } catch (cause) {
    const error = new Error("Network request failed", { cause });
    error.isNetworkError = true;
    error.message = formatApiError(error);
    throw error;
  }
  if (!res.ok) {
    let message = `Request failed (${res.status})`;
    try {
      const body = await res.json();
      message = Array.isArray(body.detail)
        ? body.detail.map((item) => item.msg || "Invalid value").join("; ")
        : body.detail || message;
      if (body.detail) message = String(message);
    } catch {
      // Preserve the status-based fallback when the server does not return JSON.
    }

    if (res.status === 401 && path !== "/auth/login") {
      window.dispatchEvent(new Event("mindpath:unauthorized"));
    }

    const error = new Error(message);
    error.status = res.status;
    error.hasServerDetail = !message.startsWith("Request failed");
    error.message = formatApiError(error);
    throw error;
  }

  if (res.status === 204) return null;
  return res.json();
}

export const api = {
  login: (email, password) => {
    const body = new URLSearchParams({ username: email, password });
    return request("/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/x-www-form-urlencoded" },
      body,
    });
  },
  me: () => request("/auth/me"),

  register: (data) => request("/auth/register", { method: "POST", body: JSON.stringify(data) }),

  previewIntake: (responses) =>
    request("/intake/screen", { method: "POST", body: JSON.stringify(responses) }),
  getIntakeAssessment: (patientId) => request(`/intake/${patientId}`),
  reviewIntakeAssessment: (patientId, data) =>
    request(`/intake/${patientId}/review`, { method: "PATCH", body: JSON.stringify(data) }),

  listPatients: () => request("/patients/"),
  getPatient: (id) => request(`/patients/${id}`),
  createPatient: (data) => request("/patients/", { method: "POST", body: JSON.stringify(data) }),
  updatePatient: (id, data) =>
    request(`/patients/${id}`, { method: "PATCH", body: JSON.stringify(data) }),

  listTherapists: () => request("/therapists/"),
  updateTherapist: (id, data) =>
    request(`/therapists/${id}`, { method: "PATCH", body: JSON.stringify(data) }),
  deleteTherapist: (id) => request(`/therapists/${id}`, { method: "DELETE" }),

  listUsers: () => request("/users/"),
  createUser: (data) => request("/users/", { method: "POST", body: JSON.stringify(data) }),
  updateUser: (id, data) =>
    request(`/users/${id}`, { method: "PATCH", body: JSON.stringify(data) }),
  deleteUser: (id) => request(`/users/${id}`, { method: "DELETE" }),

  listAppointments: (patientId) =>
    request(`/appointments/${patientId ? `?patient_id=${patientId}` : ""}`),
  createAppointment: (data) =>
    request("/appointments/", { method: "POST", body: JSON.stringify(data) }),

  listMoodLogs: (patientId) =>
    request(`/mood-logs/${patientId ? `?patient_id=${patientId}` : ""}`),
  createMoodLog: (data) =>
    request("/mood-logs/", { method: "POST", body: JSON.stringify(data) }),

  listSessionNotes: (patientId) => request(`/session-notes/?patient_id=${patientId}`),
  createSessionNote: (data) =>
    request("/session-notes/", { method: "POST", body: JSON.stringify(data) }),

  listExercises: () => request("/exercises/"),
  createExercise: (data) => request("/exercises/", { method: "POST", body: JSON.stringify(data) }),
  updateExercise: (id, data) => request(`/exercises/${id}`, { method: "PATCH", body: JSON.stringify(data) }),
  listExerciseAssignments: (patientId) =>
    request(`/exercises/assignments?patient_id=${patientId}`),
  createExerciseAssignment: (data) =>
    request("/exercises/assignments", { method: "POST", body: JSON.stringify(data) }),
  startExerciseAssignment: (id) =>
    request(`/exercises/assignments/${id}/start`, { method: "POST" }),
  logExerciseCompletion: (data) =>
    request("/exercises/completions", { method: "POST", body: JSON.stringify(data) }),

  listConsent: (patientId) => request(`/consent/${patientId ? `?patient_id=${patientId}` : ""}`),
  createConsent: (data) => request("/consent/", { method: "POST", body: JSON.stringify(data) }),
  updateConsent: (id, data) => request(`/consent/${id}`, { method: "PATCH", body: JSON.stringify(data) }),

  previewCarePlan: (patientId, data = { top_n: 5 }) =>
    request(`/care-plan/patients/${patientId}/recommendations/preview`, { method: "POST", body: JSON.stringify(data) }),
  generateCarePlan: (patientId, data = { top_n: 5 }) =>
    request(`/care-plan/patients/${patientId}/recommendations/generate`, { method: "POST", body: JSON.stringify(data) }),
  listCarePlanRecommendations: (patientId) =>
    request(`/care-plan/patients/${patientId}/recommendations`),
  getCarePlanApproachOptions: (patientId) =>
    request(`/care-plan/patients/${patientId}/approach-options`),
  approveCarePlanRecommendation: (id) =>
    request(`/care-plan/recommendations/${id}/approve`, { method: "POST" }),
  rejectCarePlanRecommendation: (id, reason) =>
    request(`/care-plan/recommendations/${id}/reject`, { method: "POST", body: JSON.stringify({ reason }) }),
  assignCarePlanRecommendation: (id) =>
    request(`/care-plan/recommendations/${id}/assign`, { method: "POST" }),

  getRiskOverview: (query = "") => request(`/risk-monitoring/overview${query ? `?${query}` : ""}`),
  previewRisk: (patientId) => request(`/risk-monitoring/patients/${patientId}/preview`, { method: "POST" }),
  computeRisk: (patientId) => request(`/risk-monitoring/patients/${patientId}/compute`, { method: "POST" }),
  recomputeAllRisk: () => request("/risk-monitoring/recompute-all", { method: "POST" }),
  getLatestRisk: (patientId) => request(`/risk-monitoring/patients/${patientId}/latest`),
  getRiskHistory: (patientId) => request(`/risk-monitoring/patients/${patientId}/history`),
  listRiskAlerts: (query = "") => request(`/risk-monitoring/alerts${query ? `?${query}` : ""}`),
  acknowledgeRiskAlert: (id, note = null) => request(`/risk-monitoring/alerts/${id}/acknowledge`, { method: "POST", body: JSON.stringify({ note }) }),
  resolveRiskAlert: (id, note) => request(`/risk-monitoring/alerts/${id}/resolve`, { method: "POST", body: JSON.stringify({ note }) }),
  dismissRiskAlert: (id, note) => request(`/risk-monitoring/alerts/${id}/dismiss`, { method: "POST", body: JSON.stringify({ note }) }),

  listGroups: () => request("/groups/"),
  createGroup: (data) => request("/groups/", { method: "POST", body: JSON.stringify(data) }),
  updateGroup: (id, data) =>
    request(`/groups/${id}`, { method: "PATCH", body: JSON.stringify(data) }),
  deleteGroup: (id) => request(`/groups/${id}`, { method: "DELETE" }),
  listGroupMembers: (id) => request(`/groups/${id}/members`),
  addGroupMember: (id, patientId) =>
    request(`/groups/${id}/members`, {
      method: "POST",
      body: JSON.stringify({ patient_id: patientId }),
    }),
  removeGroupMember: (id, patientId) =>
    request(`/groups/${id}/members/${patientId}`, { method: "DELETE" }),

  previewCohorts: (data) =>
    request("/cohort-formation/preview", { method: "POST", body: JSON.stringify(data) }),
  runCohortFormation: (data) =>
    request("/cohort-formation/run", { method: "POST", body: JSON.stringify(data) }),
  listCohortRuns: () => request("/cohort-formation/runs"),
  listAvailabilitySets: () => request("/availability-sets"),
  getMyAvailability: () => request("/patients/me/availability"),
  updateMyAvailabilitySets: (availabilitySets) =>
    request("/patients/me/availability", { method: "PATCH", body: JSON.stringify({ availability_sets: availabilitySets }) }),
  getCohortRun: (id) => request(`/cohort-formation/runs/${id}`),

  runMatching: () => request("/matching/run", { method: "POST" }),
  listMatchRecords: () => request("/matching/records"),

  listBilling: () => request("/billing/"),
  createBilling: (data) =>
    request("/billing/", { method: "POST", body: JSON.stringify(data) }),
  markBillingPaid: (id) => request(`/billing/${id}/mark-paid`, { method: "PATCH" }),
};

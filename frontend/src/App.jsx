import { Navigate, Route, Routes } from "react-router";
import ProtectedRoute from "./auth/ProtectedRoute.jsx";
import AppLayout from "./components/AppLayout.jsx";
import Appointments from "./pages/Appointments.jsx";
import Billing from "./pages/Billing.jsx";
import CarePlan from "./pages/CarePlan.jsx";
import Dashboard from "./pages/Dashboard.jsx";
import Exercises from "./pages/Exercises.jsx";
import ExerciseCatalogue from "./pages/ExerciseCatalogue.jsx";
import Groups from "./pages/Groups.jsx";
import Login from "./pages/Login.jsx";
import Matching from "./pages/Matching.jsx";
import Mood from "./pages/Mood.jsx";
import PatientDetail from "./pages/PatientDetail.jsx";
import Patients from "./pages/Patients.jsx";
import Register from "./pages/Register.jsx";
import RiskMonitoring from "./pages/RiskMonitoring.jsx";
import PatientRisk from "./pages/PatientRisk.jsx";
import Staff from "./pages/Staff.jsx";
import Therapists from "./pages/Therapists.jsx";

const ADMIN = ["ADMIN"];
const CLINICAL = ["ADMIN", "THERAPIST"];

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route path="/register" element={<Register />} />
      <Route element={<ProtectedRoute />}>
        <Route element={<AppLayout />}>
          <Route index element={<Dashboard />} />
          <Route path="appointments" element={<Appointments />} />

          <Route element={<ProtectedRoute roles={CLINICAL} />}>
            <Route path="patients" element={<Patients />} />
            <Route path="patients/:id" element={<PatientDetail />} />
            <Route path="patients/:id/care-plan" element={<CarePlan />} />
            <Route path="patients/:id/risk-monitoring" element={<PatientRisk />} />
            <Route path="risk-monitoring" element={<RiskMonitoring />} />
            <Route path="groups" element={<Groups />} />
          </Route>

          <Route element={<ProtectedRoute roles={ADMIN} />}>
            <Route path="therapists" element={<Therapists />} />
            <Route path="matching" element={<Matching />} />
            <Route path="billing" element={<Billing />} />
            <Route path="staff" element={<Staff />} />
            <Route path="exercise-catalogue" element={<ExerciseCatalogue />} />
          </Route>

          <Route element={<ProtectedRoute roles={["PATIENT"]} />}>
            <Route path="mood" element={<Mood />} />
            <Route path="exercises" element={<Exercises />} />
          </Route>

          <Route path="*" element={<Navigate to="/" replace />} />
        </Route>
      </Route>
    </Routes>
  );
}

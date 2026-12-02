import { Outlet } from "react-router";
import Sidebar from "./Sidebar.jsx";
import AppErrorBoundary from "./AppErrorBoundary.jsx";

export default function AppLayout() {
  return (
    <div className="app-shell">
      <a className="skip-link" href="#main-content">Skip to main content</a>
      <Sidebar />
      <main className="main" id="main-content">
        <AppErrorBoundary>
          <Outlet />
        </AppErrorBoundary>
      </main>
    </div>
  );
}

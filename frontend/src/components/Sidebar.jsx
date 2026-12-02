import { NavLink } from "react-router";
import { useAuth } from "../auth/AuthContext.jsx";
import Icon from "./Icon.jsx";
import SolaceBrand from "./SolaceBrand.jsx";

const navigation = {
  ADMIN: [
    { group: "Overview", items: [{ to: "/", label: "Dashboard", icon: "home", end: true }] },
    {
      group: "Practice",
      items: [
        { to: "/patients", label: "Patients", icon: "patients" },
        { to: "/therapists", label: "Therapists", icon: "therapist" },
        { to: "/matching", label: "Smart matching", icon: "matching" },
        { to: "/groups", label: "Group therapy", icon: "groups" },
        { to: "/billing", label: "Billing", icon: "billing" },
        { to: "/staff", label: "Manage staff", icon: "staff" },
        { to: "/exercise-catalogue", label: "Exercise catalogue", icon: "exercises" },
        { to: "/risk-monitoring", label: "Risk monitoring", icon: "risk" },
      ],
    },
    { group: "Schedule", items: [{ to: "/appointments", label: "Appointments", icon: "calendar" }] },
  ],
  THERAPIST: [
    { group: "Overview", items: [{ to: "/", label: "My dashboard", icon: "home", end: true }] },
    {
      group: "My practice",
      items: [
        { to: "/patients", label: "My caseload", icon: "patients" },
        { to: "/groups", label: "My groups", icon: "groups" },
        { to: "/appointments", label: "My appointments", icon: "calendar" },
        { to: "/risk-monitoring", label: "Early warnings", icon: "risk" },
      ],
    },
  ],
  PATIENT: [
    { group: "Overview", items: [{ to: "/", label: "My dashboard", icon: "home", end: true }] },
    {
      group: "My care",
      items: [
        { to: "/mood", label: "My mood", icon: "mood" },
        { to: "/exercises", label: "My exercises", icon: "exercises" },
        { to: "/appointments", label: "My appointments", icon: "calendar" },
      ],
    },
  ],
};

export default function Sidebar() {
  const { user, logout } = useAuth();
  const links = navigation[user.role] || [];

  return (
    <aside className="sidebar">
      <SolaceBrand />

      <nav className="sidebar-nav" aria-label="Primary navigation">
        {links.map((section) => (
          <div className="nav-group" key={section.group}>
            <div className="nav-label">{section.group}</div>
            {section.items.map((item) => (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.end}
                className={({ isActive }) => "nav-link" + (isActive ? " active" : "")}
              >
                <Icon name={item.icon} />
                {item.label}
              </NavLink>
            ))}
          </div>
        ))}
      </nav>

      <div className="sidebar-user">
        <div className="user-avatar">{user.fullName?.charAt(0).toUpperCase()}</div>
        <div className="user-copy">
          <strong>{user.fullName}</strong>
          <span>{user.role.toLowerCase()}</span>
        </div>
        <button className="logout-button" type="button" onClick={logout}>
          <span aria-hidden="true">↗</span> Log out
        </button>
      </div>
    </aside>
  );
}

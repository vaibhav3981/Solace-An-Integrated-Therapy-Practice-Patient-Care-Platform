import { createContext, useContext, useEffect, useMemo, useState } from "react";
import { api, AUTH_STORAGE_KEY } from "../lib/api.js";

const AuthContext = createContext(null);

function readSession() {
  try {
    return JSON.parse(localStorage.getItem(AUTH_STORAGE_KEY));
  } catch {
    return null;
  }
}

export function AuthProvider({ children }) {
  const [session, setSession] = useState(readSession);
  const [isAuthLoading, setIsAuthLoading] = useState(() => Boolean(readSession()));

  const logout = () => {
    localStorage.removeItem(AUTH_STORAGE_KEY);
    setSession(null);
  };

  useEffect(() => {
    window.addEventListener("mindpath:unauthorized", logout);
    return () => window.removeEventListener("mindpath:unauthorized", logout);
  }, []);

  useEffect(() => {
    if (!session?.access_token) {
      setIsAuthLoading(false);
      return;
    }
    let active = true;
    api.me()
      .then((profile) => {
        if (!active) return;
        setSession((current) => current ? {
          ...current,
          user_id: profile.id,
          full_name: profile.full_name,
          role: profile.role,
          therapist_id: profile.therapist_id,
          patient_id: profile.patient_id,
        } : current);
      })
      .catch(() => {})
      .finally(() => active && setIsAuthLoading(false));
    return () => { active = false; };
    // The stored token is verified once when the provider mounts.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function login(email, password) {
    const nextSession = await api.login(email, password);
    localStorage.setItem(AUTH_STORAGE_KEY, JSON.stringify(nextSession));
    setSession(nextSession);
    return nextSession;
  }

  const value = useMemo(
    () => ({
      session,
      user: session
        ? {
            id: session.user_id,
            fullName: session.full_name,
            role: session.role,
            therapistId: session.therapist_id,
            patientId: session.patient_id,
          }
        : null,
      isAuthenticated: Boolean(session?.access_token),
      isAuthLoading,
      login,
      logout,
    }),
    [session, isAuthLoading],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (!context) throw new Error("useAuth must be used within AuthProvider");
  return context;
}

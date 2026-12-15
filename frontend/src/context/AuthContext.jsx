import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { authApi } from "../api/services";
import { clearStoredToken, getStoredToken, setStoredToken } from "../utils/auth";

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [token, setToken] = useState(() => getStoredToken());
  const [loading, setLoading] = useState(() => Boolean(getStoredToken()));
  const [sessionNotice, setSessionNotice] = useState("");

  const logout = useCallback((notice = "") => {
    clearStoredToken();
    setToken(null);
    setUser(null);
    if (typeof notice === "string" && notice) {
      setSessionNotice(notice);
    }
  }, []);

  useEffect(() => {
    const handleExpired = () => {
      logout("Your session expired or is no longer valid. Please sign in again.");
    };
    window.addEventListener("aegis:auth-expired", handleExpired);
    return () => window.removeEventListener("aegis:auth-expired", handleExpired);
  }, [logout]);

  useEffect(() => {
    let active = true;
    async function hydrateSession() {
      if (!token) {
        setLoading(false);
        return;
      }
      try {
        const data = await authApi.me();
        if (active) {
          setUser(data.user);
        }
      } catch {
        if (active) {
          logout("Your session expired or is no longer valid. Please sign in again.");
        }
      } finally {
        if (active) {
          setLoading(false);
        }
      }
    }
    hydrateSession();
    return () => {
      active = false;
    };
  }, [token, logout]);

  const login = useCallback(async (email, password, expectedRole, rememberMe = false) => {
    const payload = {
      email,
      password,
      remember_me: Boolean(rememberMe),
    };
    if (expectedRole) {
      payload.expected_role = expectedRole;
    }
    const data = await authApi.login(payload);
    setStoredToken(data.access_token, Boolean(data.remember_me ?? rememberMe));
    setSessionNotice("");
    setToken(data.access_token);
    setUser(data.user);
    return data.user;
  }, []);

  const register = useCallback(async (payload) => {
    const data = await authApi.register(payload);
    return data.user;
  }, []);

  const clearSessionNotice = useCallback(() => {
    setSessionNotice("");
  }, []);

  const hasRole = useCallback(
    (...roles) => {
      if (!user) return false;
      if (!roles.length) return true;
      return roles.includes(user.role);
    },
    [user]
  );

  return (
    <AuthContext.Provider
      value={{
        user,
        token,
        loading,
        isAuthenticated: Boolean(user && token),
        sessionNotice,
        clearSessionNotice,
        login,
        register,
        logout,
        hasRole,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used inside AuthProvider");
  }
  return ctx;
}

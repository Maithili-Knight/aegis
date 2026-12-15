import { useState } from "react";
import { Link, Navigate, useLocation, useNavigate } from "react-router-dom";
import {
  Activity,
  AlertCircle,
  BrainCircuit,
  CheckCircle2,
  ClipboardCheck,
  Eye,
  EyeOff,
  Lock,
  ShieldCheck,
  Wrench,
} from "lucide-react";
import { useAuth } from "../context/AuthContext";
import {
  getDefaultRouteForRole,
  isPathAuthorizedForRole,
  ROLE_OPTIONS,
} from "../utils/auth";

const HIGHLIGHTS = [
  {
    icon: Activity,
    title: "Real-Time Telemetry & Thresholds",
    desc: "Monitor hydraulic pressure, motor power, flow, temperature, and vibration with Admin-governed physical bounds.",
  },
  {
    icon: BrainCircuit,
    title: "Explainable ML & Anomaly Detection",
    desc: "Identify internal pump leakage classes and Isolation Forest outliers backed by per-prediction SHAP attributions.",
  },
  {
    icon: ClipboardCheck,
    title: "Risk Prioritization & Dispatch",
    desc: "Rank critical assets transparently and execute role-scoped maintenance work orders with immutable logs.",
  },
];

const ROLE_VISUALS = {
  ADMIN: {
    icon: ShieldCheck,
    activeCard: "bg-sky-500/12 border-sky-400 ring-1 ring-sky-400/50",
    activeIcon: "bg-sky-500/20 text-sky-300 border-sky-400/40",
    activeBadge: "text-sky-300",
  },
  MAINTENANCE_MANAGER: {
    icon: Activity,
    activeCard: "bg-amber-500/12 border-amber-400 ring-1 ring-amber-400/50",
    activeIcon: "bg-amber-500/20 text-amber-300 border-amber-400/40",
    activeBadge: "text-amber-300",
  },
  TECHNICIAN: {
    icon: Wrench,
    activeCard: "bg-teal-500/12 border-teal-400 ring-1 ring-teal-400/50",
    activeIcon: "bg-teal-500/20 text-teal-300 border-teal-400/40",
    activeBadge: "text-teal-300",
  },
};

export default function LoginPage() {
  const { isAuthenticated, user, login, sessionNotice, clearSessionNotice } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const requestedFrom = location.state?.from?.pathname;

  const [selectedRole, setSelectedRole] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [rememberMe, setRememberMe] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  if (isAuthenticated && user) {
    return <Navigate to={getDefaultRouteForRole(user.role)} replace />;
  }

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError("");
    clearSessionNotice();

    if (!selectedRole) {
      setError("Please select your role (Admin, Manager, or Technician) before signing in.");
      return;
    }

    const trimmedEmail = email.trim().toLowerCase();
    if (!trimmedEmail || !trimmedEmail.includes("@")) {
      setError("Please enter a valid work email address.");
      return;
    }

    if (!password) {
      setError("Password is required.");
      return;
    }

    setSubmitting(true);
    try {
      const authenticatedUser = await login(trimmedEmail, password, selectedRole, rememberMe);
      const defaultPath = getDefaultRouteForRole(authenticatedUser.role);
      const canUseRequestedPath =
        requestedFrom &&
        requestedFrom !== "/" &&
        requestedFrom !== "/login" &&
        requestedFrom !== "/register" &&
        !(authenticatedUser.role === "TECHNICIAN" && requestedFrom === "/dashboard") &&
        isPathAuthorizedForRole(requestedFrom, authenticatedUser.role);

      navigate(canUseRequestedPath ? requestedFrom : defaultPath, { replace: true });
    } catch (err) {
      setError(err.message || "Authentication failed. Verify your credentials and selected role.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen bg-navy-950 flex items-center justify-center p-4 sm:p-6">
      <div className="w-full max-w-5xl grid grid-cols-1 lg:grid-cols-12 bg-navy-900 border border-navy-700 rounded-2xl overflow-hidden shadow-2xl">
        {/* Left Industrial Value Proposition Panel */}
        <div className="hidden lg:flex lg:col-span-5 flex-col justify-between p-8 bg-navy-950/80 border-r border-navy-800">
          <div>
            <div className="space-y-1.5">
              <img
                src="/aegis-logo.png"
                alt="AEGIS"
                className="h-9 w-auto object-contain"
              />
              <p className="text-[11px] font-medium tracking-wide text-slate-400">
                Industrial Asset Intelligence
              </p>
            </div>

            <h1 className="text-xl font-bold text-slate-100 mt-8 leading-snug">
              Predict failures. Explain risks. Prevent downtime.
            </h1>
            <p className="text-xs text-slate-400 mt-2 leading-relaxed">
              Predictive maintenance and reliability operations for industrial pumps and hydraulic
              circuits.
            </p>

            <div className="mt-8 space-y-4">
              {HIGHLIGHTS.map((item) => {
                const Icon = item.icon;
                return (
                  <div key={item.title} className="flex items-start gap-3">
                    <div className="w-7 h-7 rounded-lg bg-navy-900 border border-navy-700 flex items-center justify-center text-teal-400 shrink-0 mt-0.5">
                      <Icon className="w-3.5 h-3.5" />
                    </div>
                    <div>
                      <p className="text-xs font-semibold text-slate-200">{item.title}</p>
                      <p className="text-[11px] text-slate-400 mt-0.5 leading-relaxed">
                        {item.desc}
                      </p>
                    </div>
                  </div>
                );
              })}
            </div>
          </div>

          <div className="pt-6 border-t border-navy-800 space-y-1">
            <p className="text-[11px] text-slate-300 font-medium flex items-center gap-1.5">
              <Lock className="w-3.5 h-3.5 text-teal-400" />
              <span>Authoritative server-side RBAC & JWT verification</span>
            </p>
            <p className="text-[11px] text-slate-500">
              Account roles are verified against the PostgreSQL directory on every request.
            </p>
          </div>
        </div>

        {/* Right Sign-In Card */}
        <div className="lg:col-span-7 p-6 sm:p-8 flex flex-col justify-center">
          <div className="flex lg:hidden items-center gap-3 mb-6">
            <img
              src="/aegis-emblem.png"
              alt="AEGIS logo"
              className="w-10 h-10 object-contain shrink-0"
            />
            <div>
              <h1 className="text-lg font-bold text-slate-100">AEGIS Platform</h1>
              <p className="text-xs text-teal-300">
                Predict failures. Explain risks. Prevent downtime.
              </p>
            </div>
          </div>

          <div>
            <h2 className="text-lg font-semibold text-slate-100">Sign in to your account</h2>
            <p className="text-xs text-slate-400 mt-1">
              Select your operational role and authenticate with your AEGIS credentials.
            </p>
          </div>

          {sessionNotice && !error ? (
            <div
              role="status"
              className="mt-4 p-3 rounded-lg bg-amber-500/10 border border-amber-500/30 text-xs text-amber-200 flex items-start gap-2"
            >
              <AlertCircle className="w-4 h-4 text-amber-300 shrink-0 mt-0.5" />
              <span>{sessionNotice}</span>
            </div>
          ) : null}

          {error ? (
            <div
              role="alert"
              className="mt-4 p-3 rounded-lg bg-red-500/10 border border-red-500/30 text-xs text-red-200 flex items-start gap-2"
            >
              <AlertCircle className="w-4 h-4 text-red-400 shrink-0 mt-0.5" />
              <span>{error}</span>
            </div>
          ) : null}

          <form onSubmit={handleSubmit} noValidate className="mt-5 space-y-4">
            {/* Step 1: Role Selection */}
            <div>
              <div className="flex items-center justify-between mb-2">
                <label className="text-xs font-medium text-slate-300">
                  1. Select Your Role <span className="text-red-400">*</span>
                </label>
                {selectedRole ? (
                  <span className="text-[11px] text-teal-300 font-medium">
                    Selected: {ROLE_OPTIONS.find((r) => r.value === selectedRole)?.label}
                  </span>
                ) : (
                  <span className="text-[11px] text-slate-500">Required before sign-in</span>
                )}
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5" role="group" aria-label="Role selection">
                {ROLE_OPTIONS.map((role) => {
                  const visual = ROLE_VISUALS[role.value];
                  const Icon = visual.icon;
                  const active = selectedRole === role.value;
                  return (
                    <button
                      key={role.value}
                      type="button"
                      data-role={role.value}
                      aria-pressed={active}
                      onClick={() => {
                        setSelectedRole(role.value);
                        if (error) setError("");
                      }}
                      className={`text-left p-3 rounded-xl border transition-all flex flex-col justify-between gap-2 ${
                        active
                          ? visual.activeCard
                          : "bg-navy-950/80 border-navy-700 hover:border-navy-500 hover:bg-navy-800/50"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <div className="flex items-center gap-2 min-w-0">
                          <span
                            className={`w-7 h-7 rounded-lg border flex items-center justify-center shrink-0 ${
                              active
                                ? visual.activeIcon
                                : "bg-navy-900 border-navy-700 text-slate-400"
                            }`}
                          >
                            <Icon className="w-3.5 h-3.5" />
                          </span>
                          <span className="text-xs font-semibold text-slate-100">{role.label}</span>
                        </div>
                        {active ? (
                          <CheckCircle2 className={`w-4 h-4 shrink-0 ${visual.activeBadge}`} />
                        ) : (
                          <span className="w-3.5 h-3.5 rounded-full border border-navy-600 shrink-0" />
                        )}
                      </div>

                      <p className="text-[11px] text-slate-400 leading-relaxed">
                        {role.description}
                      </p>
                    </button>
                  );
                })}
              </div>
            </div>

            {/* Step 2: Credentials */}
            <div>
              <label className="block text-xs font-medium text-slate-300 mb-1.5" htmlFor="email">
                2. Email Address
              </label>
              <input
                id="email"
                type="email"
                autoComplete="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="operator@aegis.local"
                className="w-full px-3.5 py-2.5 rounded-lg bg-navy-950 border border-navy-700 text-sm text-slate-100 placeholder-slate-500 focus:outline-none focus:border-teal-500"
              />
            </div>

            <div>
              <label className="block text-xs font-medium text-slate-300 mb-1.5" htmlFor="password">
                Password
              </label>
              <div className="relative">
                <input
                  id="password"
                  type={showPassword ? "text" : "password"}
                  autoComplete="current-password"
                  required
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="Enter your password"
                  className="w-full pl-3.5 pr-11 py-2.5 rounded-lg bg-navy-950 border border-navy-700 text-sm text-slate-100 placeholder-slate-500 focus:outline-none focus:border-teal-500"
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((prev) => !prev)}
                  aria-label={showPassword ? "Hide password" : "Show password"}
                  className="absolute inset-y-0 right-0 px-3 flex items-center text-slate-400 hover:text-slate-200 transition-colors"
                >
                  {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                </button>
              </div>
            </div>

            {/* Secure Session Persistence Toggle */}
            <div className="flex items-start justify-between gap-3 pt-0.5">
              <label htmlFor="remember-me" className="flex items-start gap-2.5 cursor-pointer select-none">
                <input
                  id="remember-me"
                  type="checkbox"
                  checked={rememberMe}
                  onChange={(e) => setRememberMe(e.target.checked)}
                  className="mt-0.5 h-4 w-4 rounded border-navy-600 bg-navy-950 text-teal-500 focus:ring-teal-500/40"
                />
                <span className="text-xs text-slate-300 leading-tight">
                  Keep me signed in on this device (7 days)
                  <span className="block text-[11px] text-slate-500 mt-0.5">
                    Unchecked uses a session-only token cleared when closing the browser.
                  </span>
                </span>
              </label>
            </div>

            <button
              type="submit"
              disabled={submitting}
              className="w-full py-2.5 px-4 rounded-lg bg-teal-500 hover:bg-teal-400 disabled:opacity-60 text-navy-950 font-semibold text-sm transition-colors"
            >
              {submitting ? "Authenticating..." : "Sign In"}
            </button>
          </form>

          <div className="mt-5 pt-4 border-t border-navy-800 space-y-2 text-center text-xs text-slate-400">
            <p>
              Need a technician account?{" "}
              <Link to="/register" className="text-teal-300 hover:text-teal-200 font-medium">
                Register here
              </Link>
            </p>
            <p className="text-[11px] text-slate-500">
              Forgot your password or need Admin/Manager access? Contact your AEGIS system
              administrator.
            </p>
          </div>
        </div>
      </div>
    </div>
  );
}

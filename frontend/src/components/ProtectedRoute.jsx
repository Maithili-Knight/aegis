import { Link, Navigate, useLocation } from "react-router-dom";
import { ShieldAlert } from "lucide-react";
import { useAuth } from "../context/AuthContext";
import { getDefaultRouteForRole } from "../utils/auth";
import { LoadingState } from "./ui/States";

export default function ProtectedRoute({ children, allowedRoles = [] }) {
  const { isAuthenticated, loading, user } = useAuth();
  const location = useLocation();

  if (loading) {
    return (
      <div className="min-h-screen bg-navy-950 flex items-center justify-center">
        <LoadingState message="Verifying AEGIS session..." />
      </div>
    );
  }

  if (!isAuthenticated) {
    return <Navigate to="/login" state={{ from: location }} replace />;
  }

  if (allowedRoles.length > 0 && !allowedRoles.includes(user.role)) {
    const homePath = getDefaultRouteForRole(user.role);
    return (
      <div className="min-h-[60vh] flex items-center justify-center p-6">
        <div className="max-w-md w-full bg-navy-900 border border-red-500/30 rounded-xl p-6 text-center space-y-4">
          <ShieldAlert className="w-10 h-10 text-red-400 mx-auto" />
          <div>
            <h2 className="text-lg font-semibold text-slate-100">Access Restricted</h2>
            <p className="text-sm text-slate-400 mt-1">
              Your role (<span className="text-slate-200 font-medium">{user.role}</span>) does not
              have permission to access this view.
            </p>
          </div>
          <div>
            <Link
              to={homePath}
              className="inline-flex items-center justify-center px-4 py-2 rounded-lg bg-teal-500 hover:bg-teal-400 text-navy-950 font-semibold text-xs transition-colors"
            >
              Return to My Workspace
            </Link>
          </div>
        </div>
      </div>
    );
  }

  return children;
}

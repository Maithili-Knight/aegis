import { lazy, Suspense } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import Layout from "./components/Layout";
import ProtectedRoute from "./components/ProtectedRoute";
import { LoadingState } from "./components/ui/States";
import { AuthProvider, useAuth } from "./context/AuthContext";
import { RealtimeProvider } from "./context/RealtimeContext";
import { getDefaultRouteForRole } from "./utils/auth";

const LoginPage = lazy(() => import("./pages/LoginPage"));
const RegisterPage = lazy(() => import("./pages/RegisterPage"));
const DashboardPage = lazy(() => import("./pages/DashboardPage"));
const AssetsPage = lazy(() => import("./pages/AssetsPage"));
const AssetDetailPage = lazy(() => import("./pages/AssetDetailPage"));
const PrioritizationPage = lazy(() => import("./pages/PrioritizationPage"));
const AiInsightsPage = lazy(() => import("./pages/AiInsightsPage"));
const SensorsPage = lazy(() => import("./pages/SensorsPage"));
const AlertsPage = lazy(() => import("./pages/AlertsPage"));
const WorkOrdersPage = lazy(() => import("./pages/WorkOrdersPage"));
const WorkOrderDetailPage = lazy(() => import("./pages/WorkOrderDetailPage"));
const ThresholdsPage = lazy(() => import("./pages/ThresholdsPage"));
const ModelGovernancePage = lazy(() => import("./pages/ModelGovernancePage"));
const UsersPage = lazy(() => import("./pages/UsersPage"));

function PageFallback() {
  return (
    <div className="min-h-[50vh] flex items-center justify-center">
      <LoadingState message="Loading module..." />
    </div>
  );
}

function RoleLandingRedirect() {
  const { user } = useAuth();
  return <Navigate to={getDefaultRouteForRole(user?.role)} replace />;
}

export default function App() {
  return (
    <AuthProvider>
      <RealtimeProvider>
        <BrowserRouter>
        <Suspense
          fallback={
            <div className="min-h-screen bg-navy-950 flex items-center justify-center">
              <LoadingState message="Loading AEGIS..." />
            </div>
          }
        >
          <Routes>
            <Route path="/login" element={<LoginPage />} />
            <Route path="/register" element={<RegisterPage />} />

            <Route
              path="/"
              element={
                <ProtectedRoute>
                  <Layout />
                </ProtectedRoute>
              }
            >
              <Route index element={<RoleLandingRedirect />} />
              <Route
                path="dashboard"
                element={
                  <Suspense fallback={<PageFallback />}>
                    <DashboardPage />
                  </Suspense>
                }
              />
              <Route
                path="assets"
                element={
                  <Suspense fallback={<PageFallback />}>
                    <AssetsPage />
                  </Suspense>
                }
              />
              <Route
                path="assets/:id"
                element={
                  <Suspense fallback={<PageFallback />}>
                    <AssetDetailPage />
                  </Suspense>
                }
              />
              <Route
                path="prioritization"
                element={
                  <ProtectedRoute allowedRoles={["ADMIN", "MAINTENANCE_MANAGER"]}>
                    <Suspense fallback={<PageFallback />}>
                      <PrioritizationPage />
                    </Suspense>
                  </ProtectedRoute>
                }
              />
              <Route
                path="ai-insights"
                element={
                  <ProtectedRoute allowedRoles={["ADMIN", "MAINTENANCE_MANAGER"]}>
                    <Suspense fallback={<PageFallback />}>
                      <AiInsightsPage />
                    </Suspense>
                  </ProtectedRoute>
                }
              />
              <Route
                path="model-ops"
                element={
                  <ProtectedRoute allowedRoles={["ADMIN", "MAINTENANCE_MANAGER"]}>
                    <Suspense fallback={<PageFallback />}>
                      <ModelGovernancePage />
                    </Suspense>
                  </ProtectedRoute>
                }
              />
              <Route
                path="sensors"
                element={
                  <Suspense fallback={<PageFallback />}>
                    <SensorsPage />
                  </Suspense>
                }
              />
              <Route
                path="alerts"
                element={
                  <ProtectedRoute allowedRoles={["ADMIN", "MAINTENANCE_MANAGER"]}>
                    <Suspense fallback={<PageFallback />}>
                      <AlertsPage />
                    </Suspense>
                  </ProtectedRoute>
                }
              />
              <Route
                path="work-orders"
                element={
                  <Suspense fallback={<PageFallback />}>
                    <WorkOrdersPage />
                  </Suspense>
                }
              />
              <Route
                path="work-orders/:id"
                element={
                  <Suspense fallback={<PageFallback />}>
                    <WorkOrderDetailPage />
                  </Suspense>
                }
              />
              <Route
                path="thresholds"
                element={
                  <ProtectedRoute allowedRoles={["ADMIN"]}>
                    <Suspense fallback={<PageFallback />}>
                      <ThresholdsPage />
                    </Suspense>
                  </ProtectedRoute>
                }
              />
              <Route
                path="users"
                element={
                  <ProtectedRoute allowedRoles={["ADMIN"]}>
                    <Suspense fallback={<PageFallback />}>
                      <UsersPage />
                    </Suspense>
                  </ProtectedRoute>
                }
              />
            </Route>

            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </Suspense>
      </BrowserRouter>
      </RealtimeProvider>
    </AuthProvider>
  );
}

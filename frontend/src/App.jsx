import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import Layout from "./components/Layout";
import ProtectedRoute from "./components/ProtectedRoute";
import { AuthProvider } from "./context/AuthContext";
import AiInsightsPage from "./pages/AiInsightsPage";
import AlertsPage from "./pages/AlertsPage";
import AssetDetailPage from "./pages/AssetDetailPage";
import AssetsPage from "./pages/AssetsPage";
import DashboardPage from "./pages/DashboardPage";
import LoginPage from "./pages/LoginPage";
import PrioritizationPage from "./pages/PrioritizationPage";
import RegisterPage from "./pages/RegisterPage";
import SensorsPage from "./pages/SensorsPage";
import UsersPage from "./pages/UsersPage";
import WorkOrdersPage from "./pages/WorkOrdersPage";

export default function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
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
            <Route index element={<Navigate to="/dashboard" replace />} />
            <Route path="dashboard" element={<DashboardPage />} />
            <Route path="assets" element={<AssetsPage />} />
            <Route path="assets/:id" element={<AssetDetailPage />} />
            <Route path="prioritization" element={<PrioritizationPage />} />
            <Route path="ai-insights" element={<AiInsightsPage />} />
            <Route path="sensors" element={<SensorsPage />} />
            <Route path="alerts" element={<AlertsPage />} />
            <Route path="work-orders" element={<WorkOrdersPage />} />
            <Route
              path="users"
              element={
                <ProtectedRoute allowedRoles={["ADMIN", "MAINTENANCE_MANAGER"]}>
                  <UsersPage />
                </ProtectedRoute>
              }
            />
          </Route>

          <Route path="*" element={<Navigate to="/dashboard" replace />} />
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  );
}

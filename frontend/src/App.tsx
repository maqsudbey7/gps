import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { AuthProvider, useAuth } from "./auth/AuthContext";
import Layout from "./components/Layout";
import { ToastProvider } from "./components/ui";
import AnalyticsPage from "./pages/AnalyticsPage";
import DashboardPage from "./pages/DashboardPage";
import DevicesPage from "./pages/DevicesPage";
import DriversPage from "./pages/DriversPage";
import AdminPage from "./pages/AdminPage";
import FuelPage from "./pages/FuelPage";
import GeofencesPage from "./pages/GeofencesPage";
import LivePage from "./pages/LivePage";
import LoginPage from "./pages/LoginPage";
import NotificationsPage from "./pages/NotificationsPage";
import ReportsPage from "./pages/ReportsPage";
import RoutesPage from "./pages/RoutesPage";
import TripsPage from "./pages/TripsPage";
import VehicleDetailPage from "./pages/VehicleDetailPage";
import VehiclesPage from "./pages/VehiclesPage";

function Protected() {
  const { user, ready } = useAuth();
  if (!ready) return null;
  return user ? <Layout /> : <Navigate to="/login" replace />;
}

export const queryClient = new QueryClient({ defaultOptions: { queries: { retry: 1, refetchOnWindowFocus: false } } });

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route element={<Protected />}>
        <Route path="/" element={<Home />} />
        <Route path="/live" element={<LivePage />} />
        <Route path="/geofences" element={<GeofencesPage />} />
        <Route path="/notifications" element={<NotificationsPage />} />
        <Route path="/reports" element={<ReportsPage />} />
        <Route path="/analytics" element={<AnalyticsPage />} />
        <Route path="/fuel" element={<FuelPage />} />
        <Route path="/admin" element={<AdminPage />} />
        <Route path="/routes" element={<RoutesPage />} />
        <Route path="/trips" element={<TripsPage />} />
        <Route path="/vehicles" element={<VehiclesPage />} />
        <Route path="/vehicles/:id" element={<VehicleDetailPage />} />
        <Route path="/drivers" element={<DriversPage />} />
        <Route path="/devices" element={<DevicesPage />} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}

/** Super Admin tashkilotga bog'lanmagan: bosh sahifa o'rniga admin panelga yo'naltiriladi. */
function Home() {
  const { user } = useAuth();
  return user?.organization_id == null ? <Navigate to="/admin" replace /> : <DashboardPage />;
}

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <ToastProvider>
          <BrowserRouter><AppRoutes /></BrowserRouter>
        </ToastProvider>
      </AuthProvider>
    </QueryClientProvider>
  );
}

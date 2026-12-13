import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { AppShell } from './components/AppShell.tsx';
import { LoadingState } from './components/States.tsx';
import { AuthProvider, useAuth } from './hooks/useAuth.tsx';
import { AnalyticsPage } from './pages/AnalyticsPage.tsx';
import { ChargersPage } from './pages/ChargersPage.tsx';
import { DashboardPage } from './pages/DashboardPage.tsx';
import { EmployeesPage } from './pages/EmployeesPage.tsx';
import { EnergyPage } from './pages/EnergyPage.tsx';
import { LandingPage } from './pages/LandingPage.tsx';
import { LoginPage } from './pages/LoginPage.tsx';
import { OptimizationLabPage } from './pages/OptimizationLabPage.tsx';
import { ParkingPage } from './pages/ParkingPage.tsx';
import { ProfilePage } from './pages/ProfilePage.tsx';
import { SettingsPage } from './pages/SettingsPage.tsx';
import { SimulationPage } from './pages/SimulationPage.tsx';

function RequireOnboarded({ children }: { children: React.ReactNode }) {
  const { loading, profile } = useAuth();
  if (loading) {
    return (
      <div className="min-h-screen bg-bg p-8">
        <LoadingState message="Verifying Firebase session..." />
      </div>
    );
  }
  if (!profile?.onboarded) {
    return <Navigate to="/login" replace />;
  }
  return <>{children}</>;
}

export function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <Routes>
          <Route path="/" element={<LandingPage />} />
          <Route path="/login" element={<LoginPage />} />
          <Route
            element={
              <RequireOnboarded>
                <AppShell />
              </RequireOnboarded>
            }
          >
            <Route path="/dashboard" element={<DashboardPage />} />
            <Route path="/parking" element={<ParkingPage />} />
            <Route path="/chargers" element={<ChargersPage />} />
            <Route path="/employees" element={<EmployeesPage />} />
            <Route path="/analytics" element={<AnalyticsPage />} />
            <Route path="/optimization" element={<OptimizationLabPage />} />
            <Route path="/energy" element={<EnergyPage />} />
            <Route path="/simulation" element={<SimulationPage />} />
            <Route path="/settings" element={<SettingsPage />} />
            <Route path="/profile" element={<ProfilePage />} />
          </Route>
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  );
}

export default App;

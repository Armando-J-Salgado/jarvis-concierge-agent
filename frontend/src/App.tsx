import { useMemo } from "react";
import { createApiClient } from "./api/client";
import { readDashboardToken } from "./config/token";
import { Dashboard } from "./components/Dashboard";
import { DashboardProvider } from "./state/DashboardProvider";

export default function App() {
  const token = useMemo(() => readDashboardToken(document), []);
  const api = useMemo(() => createApiClient({ token: token ?? "" }), [token]);
  return (
    <DashboardProvider token={token} api={api}>
      <Dashboard />
    </DashboardProvider>
  );
}

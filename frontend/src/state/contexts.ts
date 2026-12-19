import { createContext, useContext, type Dispatch } from "react";
import type { ApiClient } from "../api/client";
import type { DashboardAction, DashboardState } from "./reducer";

export interface DashboardContextValue {
  state: DashboardState;
  dispatch: Dispatch<DashboardAction>;
}

export const DashboardContext = createContext<DashboardContextValue | null>(null);
export const ApiContext = createContext<ApiClient | null>(null);

export function useDashboard(): DashboardContextValue {
  const value = useContext(DashboardContext);
  if (value === null) {
    throw new Error("useDashboard must be used inside DashboardProvider");
  }
  return value;
}

export function useApi(): ApiClient {
  const value = useContext(ApiContext);
  if (value === null) {
    throw new Error("useApi must be used inside DashboardProvider");
  }
  return value;
}

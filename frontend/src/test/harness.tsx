import { useEffect, useReducer, type ReactNode } from "react";
import type { ApiClient } from "../api/client";
import { ApiContext, DashboardContext } from "../state/contexts";
import { dashboardReducer, initialState } from "../state/reducer";
import { probe } from "./probe";

/** A panel under the real reducer, so the events and the reads show as they do in the app. */
export function Harness({ api, children }: { api: ApiClient; children: ReactNode }) {
  const [state, dispatch] = useReducer(dashboardReducer, initialState("open"));
  useEffect(() => {
    probe.dispatch = dispatch;
  }, [dispatch]);
  return (
    <ApiContext.Provider value={api}>
      <DashboardContext.Provider value={{ state, dispatch }}>{children}</DashboardContext.Provider>
    </ApiContext.Provider>
  );
}

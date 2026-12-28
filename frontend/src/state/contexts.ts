import { createContext, useContext, type Dispatch } from "react";
import type { ApiClient } from "../api/client";
import type { DashboardEvent } from "../events/schema";
import type { DashboardAction, DashboardState } from "./reducer";

export interface DashboardContextValue {
  state: DashboardState;
  dispatch: Dispatch<DashboardAction>;
}

export const DashboardContext = createContext<DashboardContextValue | null>(null);
export const ApiContext = createContext<ApiClient | null>(null);

/** Receives each live event once. Returns the function that stops the listening. */
export type EventListener = (event: DashboardEvent) => void;
export type SubscribeToEvents = (listener: EventListener) => () => void;

/** The default does nothing: a component outside the provider simply hears no events. */
export const EventsContext = createContext<SubscribeToEvents>(() => () => undefined);

/** The live events of the WebSocket, for the voice (plan phase 6). `subscribe` is stable. */
export function useDashboardEvents(): SubscribeToEvents {
  return useContext(EventsContext);
}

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

import { useCallback, useEffect, useMemo, useReducer, useRef, type ReactNode } from "react";
import { ApiError, type ApiClient } from "../api/client";
import type { DashboardEvent } from "../events/schema";
import { createEventSocket, type SocketFactory } from "../events/socket";
import { ApiContext, DashboardContext, EventsContext, type EventListener, type SubscribeToEvents } from "./contexts";
import { dashboardReducer, initialState } from "./reducer";

interface DashboardProviderProps {
  /** The session token from the page, or null when the page has none. */
  token: string | null;
  api: ApiClient;
  children: ReactNode;
  /** Tests inject a fake socket; the app uses the browser's WebSocket. */
  createSocket?: SocketFactory;
}

/** Owns the WebSocket and the dashboard state. Nothing is read from Notion here (D-057). */
export function DashboardProvider({ token, api, children, createSocket }: DashboardProviderProps) {
  const [state, dispatch] = useReducer(dashboardReducer, token, (value) =>
    initialState(value === null ? "no-token" : "connecting"),
  );

  // The listeners of the live events (the voice). A Set: each listener hears an event once.
  const listeners = useRef(new Set<EventListener>());
  const subscribe = useCallback<SubscribeToEvents>((listener) => {
    listeners.current.add(listener);
    return () => {
      listeners.current.delete(listener);
    };
  }, []);

  useEffect(() => {
    if (token === null) {
      return;
    }
    const socket = createEventSocket({
      origin: window.location.origin,
      createSocket,
      // POST /ws/ticket is the token check: a 401 there means the token is refused (D-063).
      requestTicket: () => api.requestSocketTicket(),
      isRefused: (error) => error instanceof ApiError && error.status === 401,
      onEvent: (event: DashboardEvent) => {
        dispatch({ type: "event", event });
        for (const listener of listeners.current) {
          listener(event);
        }
      },
      onState: (connection) => {
        dispatch({ type: "socket", state: connection });
        if (connection === "open") {
          api
            .getQuota()
            .then((quota) => dispatch({ type: "quota", quota }))
            .catch(() => undefined);
        }
      },
    });
    return () => {
      socket.close();
    };
  }, [token, api, createSocket]);

  const value = useMemo(() => ({ state, dispatch }), [state]);

  return (
    <ApiContext.Provider value={api}>
      <DashboardContext.Provider value={value}>
        <EventsContext.Provider value={subscribe}>{children}</EventsContext.Provider>
      </DashboardContext.Provider>
    </ApiContext.Provider>
  );
}

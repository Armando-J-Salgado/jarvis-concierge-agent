import type { Dispatch } from "react";
import type { DashboardAction } from "../state/reducer";

/** The dispatch of the harness under render, so a test can send the events a screen gets. */
export const probe: { dispatch: Dispatch<DashboardAction> | null } = { dispatch: null };

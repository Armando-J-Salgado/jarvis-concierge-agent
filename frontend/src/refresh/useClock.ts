import { useEffect, useState } from "react";

/** The real clock. Panels take a clock as a prop so that tests can fix the time. */
export const systemClock = (): Date => new Date();

/** The current time, read again every `everyMs` so that "updated 5 min ago" stays right. */
export function useClock(clock: () => Date, everyMs = 30_000): Date {
  const [now, setNow] = useState<Date>(clock);
  useEffect(() => {
    const timer = setInterval(() => setNow(clock()), everyMs);
    return () => clearInterval(timer);
  }, [clock, everyMs]);
  return now;
}

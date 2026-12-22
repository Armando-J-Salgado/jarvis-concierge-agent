/**
 * "updated 5 min ago" for the time of the last read that worked, or null before the first read.
 * The text is English (D-051); the clock is passed in, so tests fix it.
 */
export function updatedAgo(updatedAt: string | null, now: Date): string | null {
  if (updatedAt === null) {
    return null;
  }
  const then = Date.parse(updatedAt);
  if (Number.isNaN(then)) {
    return null;
  }
  const minutes = Math.floor((now.getTime() - then) / 60_000);
  if (minutes < 1) {
    return "updated just now";
  }
  if (minutes < 60) {
    return `updated ${minutes} min ago`;
  }
  const hours = Math.floor(minutes / 60);
  if (hours < 24) {
    return `updated ${hours} h ago`;
  }
  return `updated ${Math.floor(hours / 24)} d ago`;
}

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Clip, Pulse } from "./audio";
import type { PhraseKey } from "./phrases";
import { PULSE_MAX_MS, createWaiting, type WaitingInput } from "./waiting";

const base: WaitingInput = {
  sentAt: null,
  summary: false,
  topic: null,
  topicAt: null,
  hasText: false,
  working: true,
  allowed: true,
  speaking: false,
};

interface Rig {
  waiting: ReturnType<typeof createWaiting>;
  said: PhraseKey[];
  pulse: { start: ReturnType<typeof vi.fn>; stop: ReturnType<typeof vi.fn> };
}

/** The phrases last 1 s each; the pulse is a pair of spies. */
function rig(cached: PhraseKey[] = ["calendar", "mail", "todos", "news", "generic", "summary"]): Rig {
  const said: PhraseKey[] = [];
  const pulse = { start: vi.fn(), stop: vi.fn() };
  const cachedSet = new Set(cached);
  let lastKey: PhraseKey = "generic";
  const waiting = createWaiting({
    now: () => Date.now(),
    clip: (key) => {
      lastKey = key;
      return cachedSet.has(key) ? ({ seconds: 1 } as Clip) : null;
    },
    sayFirst: () => {
      said.push(lastKey);
      return new Promise<void>((resolve) => setTimeout(resolve, 1000));
    },
    pulse: pulse as unknown as Pulse,
  });
  return { waiting, said, pulse };
}

let t0 = 0;
beforeEach(() => {
  vi.useFakeTimers();
  t0 = Date.now();
});
afterEach(() => {
  vi.useRealTimers();
});

const sent = (overrides: Partial<WaitingInput> = {}): WaitingInput => ({ ...base, sentAt: t0, ...overrides });

describe("createWaiting: the phrase", () => {
  it("says the generic phrase at 4 s when there is no topic and no text", async () => {
    const r = rig();
    r.waiting.update(sent());
    await vi.advanceTimersByTimeAsync(3_900);
    expect(r.said).toEqual([]);
    await vi.advanceTimersByTimeAsync(200);
    expect(r.said).toEqual(["generic"]);
  });

  it("says the topic's phrase once the topic is known, not before 1.2 s", async () => {
    const r = rig();
    r.waiting.update(sent({ topic: "calendar", topicAt: t0 + 300 }));
    await vi.advanceTimersByTimeAsync(1_100);
    expect(r.said).toEqual([]);
    await vi.advanceTimersByTimeAsync(200);
    expect(r.said).toEqual(["calendar"]);
  });

  it("says nothing when the text arrives first", async () => {
    const r = rig();
    r.waiting.update(sent());
    r.waiting.update(sent({ hasText: true }));
    await vi.advanceTimersByTimeAsync(10_000);
    expect(r.said).toEqual([]);
  });

  it("says one phrase per order, even when the topic comes later", async () => {
    const r = rig();
    r.waiting.update(sent());
    await vi.advanceTimersByTimeAsync(4_100);
    r.waiting.update(sent({ topic: "mail", topicAt: t0 + 5_000 }));
    await vi.advanceTimersByTimeAsync(10_000);
    expect(r.said).toEqual(["generic"]);
  });

  it("says no phrase when the voice is not allowed (recording, muted or off)", async () => {
    const r = rig();
    r.waiting.update(sent({ allowed: false }));
    await vi.advanceTimersByTimeAsync(10_000);
    expect(r.said).toEqual([]);
  });

  it("says no phrase when the clip is not ready, and does not say another one", async () => {
    const r = rig(["mail"]);
    r.waiting.update(sent());
    await vi.advanceTimersByTimeAsync(5_000);
    expect(r.said).toEqual([]);
  });

  it("says the summary phrase at once when it is cached, and no other phrase for the summary", async () => {
    const r = rig();
    r.waiting.update(sent({ summary: true }));
    await vi.advanceTimersByTimeAsync(10_000);
    expect(r.said).toEqual(["summary"]);
  });

  it("says nothing for the summary when its phrase is not cached", async () => {
    const r = rig(["generic"]);
    r.waiting.update(sent({ summary: true }));
    await vi.advanceTimersByTimeAsync(10_000);
    expect(r.said).toEqual([]);
  });
});

describe("createWaiting: the pulse", () => {
  it("enters 2 s after the send when no phrase was said", async () => {
    const r = rig();
    r.waiting.update(sent({ hasText: true }));
    await vi.advanceTimersByTimeAsync(1_900);
    expect(r.pulse.start).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(200);
    expect(r.pulse.start).toHaveBeenCalledTimes(1);
  });

  it("enters 0.6 s after the phrase has ended", async () => {
    const r = rig();
    r.waiting.update(sent({ topic: "calendar", topicAt: t0 + 300 }));
    // The phrase is due at 1.2 s, lasts 1 s: it ends at 2.2 s, so the pulse enters at 2.8 s.
    await vi.advanceTimersByTimeAsync(2_700);
    expect(r.pulse.start).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(200);
    expect(r.pulse.start).toHaveBeenCalledTimes(1);
  });

  it("fades out with 0.25 s as soon as the voice speaks", async () => {
    const r = rig();
    r.waiting.update(sent({ hasText: true }));
    await vi.advanceTimersByTimeAsync(2_100);
    expect(r.pulse.start).toHaveBeenCalled();
    r.waiting.update(sent({ hasText: true, speaking: true }));
    expect(r.pulse.stop).toHaveBeenCalledWith(0.25);
  });

  it("does not play when nothing is worked on, or while recording", async () => {
    const r = rig();
    r.waiting.update(sent({ working: false, hasText: true }));
    await vi.advanceTimersByTimeAsync(5_000);
    expect(r.pulse.start).not.toHaveBeenCalled();
    r.waiting.update(sent({ allowed: false, hasText: true }));
    await vi.advanceTimersByTimeAsync(5_000);
    expect(r.pulse.start).not.toHaveBeenCalled();
  });

  it("is cut by silence, and comes back only with the next order", async () => {
    const r = rig();
    r.waiting.update(sent({ hasText: true }));
    await vi.advanceTimersByTimeAsync(2_100);
    r.waiting.silence();
    expect(r.pulse.stop).toHaveBeenCalledWith(0.25);
    r.waiting.update(sent({ hasText: true }));
    await vi.advanceTimersByTimeAsync(10_000);
    expect(r.pulse.start).toHaveBeenCalledTimes(1);
    // A new order, sent at 20 s on the clock, plays again after its 2 s.
    await vi.advanceTimersByTimeAsync(10_000);
    r.waiting.update({ ...sent({ hasText: true }), sentAt: Date.now() });
    await vi.advanceTimersByTimeAsync(2_100);
    expect(r.pulse.start).toHaveBeenCalledTimes(2);
  });

  it("is cut after 3 minutes, whatever the state says", async () => {
    const r = rig();
    r.waiting.update(sent({ hasText: true }));
    await vi.advanceTimersByTimeAsync(2_100);
    await vi.advanceTimersByTimeAsync(PULSE_MAX_MS);
    expect(r.pulse.stop).toHaveBeenCalledWith(0.25);
  });

  it("stops and frees the sound when disposed", async () => {
    const r = rig();
    r.waiting.update(sent({ hasText: true }));
    await vi.advanceTimersByTimeAsync(2_100);
    r.waiting.dispose();
    expect(r.pulse.stop).toHaveBeenCalledTimes(1);
    r.waiting.update(sent({ hasText: true }));
    await vi.advanceTimersByTimeAsync(10_000);
    expect(r.pulse.start).toHaveBeenCalledTimes(1);
  });
});

it("stops the pulse while a phrase is said, and brings it back after it", async () => {
  const r = rig();
  r.waiting.update(sent());
  await vi.advanceTimersByTimeAsync(2_100);
  expect(r.pulse.start).toHaveBeenCalledTimes(1);
  await vi.advanceTimersByTimeAsync(2_000);
  expect(r.said).toEqual(["generic"]);
  expect(r.pulse.stop).toHaveBeenCalledTimes(1);
  await vi.advanceTimersByTimeAsync(1_700);
  expect(r.pulse.start).toHaveBeenCalledTimes(2);
});

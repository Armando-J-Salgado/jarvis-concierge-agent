import { describe, expect, it } from "vitest";
import { BLOCK_SAMPLES, blocksBefore, createBlockBuffer, blocksToSamples, MAX_ORDER_BLOCKS, PRE_ROLL_BLOCKS, FOLLOW_PRE_BLOCKS, INTERRUPT_PRE_BLOCKS, LIMIT_BLOCKS } from "./blocks";

function block(value: number): Int16Array {
  return new Int16Array(BLOCK_SAMPLES).fill(value);
}

describe("createBlockBuffer", () => {
  it("keeps the newest blocks up to its size and drops the oldest", () => {
    const buffer = createBlockBuffer(3);
    for (const value of [1, 2, 3, 4]) {
      buffer.push(block(value));
    }
    expect(buffer.size()).toBe(3);
    expect(buffer.tail(3).map((item) => item[0])).toEqual([2, 3, 4]);
  });

  it("returns the last n blocks, oldest first, and never more than it has", () => {
    const buffer = createBlockBuffer(10);
    buffer.push(block(1));
    buffer.push(block(2));
    expect(buffer.tail(1).map((item) => item[0])).toEqual([2]);
    expect(buffer.tail(5).map((item) => item[0])).toEqual([1, 2]);
  });

  it("empties on clear", () => {
    const buffer = createBlockBuffer(3);
    buffer.push(block(1));
    buffer.clear();
    expect(buffer.size()).toBe(0);
    expect(buffer.tail(3)).toEqual([]);
  });
});

describe("blocksToSamples", () => {
  it("turns PCM16 blocks into float samples from -1 to 1, in order", () => {
    const first = new Int16Array(BLOCK_SAMPLES).fill(16384);
    const second = new Int16Array(BLOCK_SAMPLES).fill(-32768);
    const samples = blocksToSamples([first, second]);
    expect(samples.length).toBe(2 * BLOCK_SAMPLES);
    expect(samples[0]).toBeCloseTo(0.5, 4);
    expect(samples[BLOCK_SAMPLES]).toBeCloseTo(-1, 4);
  });
});

describe("the sizes of the voice memory", () => {
  it("keeps 2 s before the phrase, 1 s before a speech start and 32 s at most per order", () => {
    expect(PRE_ROLL_BLOCKS * 80).toBe(2000);
    expect(FOLLOW_PRE_BLOCKS * 80).toBeGreaterThanOrEqual(1000);
    expect(MAX_ORDER_BLOCKS * 80).toBe(32000);
    expect(LIMIT_BLOCKS * 80).toBe(30000);
  });
});

describe("blocksBefore: Jarvis's own voice stays out of the order", () => {
  it("keeps 2 s before the phrase and 1 s before a follow-up when Jarvis was quiet", () => {
    expect(blocksBefore("wake", Infinity)).toBe(PRE_ROLL_BLOCKS);
    expect(blocksBefore("follow", Infinity)).toBe(FOLLOW_PRE_BLOCKS);
  });

  it("starts at the end of the phrase when it interrupts Jarvis, or comes right after its voice", () => {
    expect(blocksBefore("wake", -1)).toBe(INTERRUPT_PRE_BLOCKS);
    expect(blocksBefore("wake", 6)).toBe(INTERRUPT_PRE_BLOCKS);
  });

  it("goes back only to the end of Jarvis's voice when the whole phrase fits after it", () => {
    expect(blocksBefore("wake", 18)).toBe(18);
    expect(blocksBefore("follow", 4)).toBe(4);
    expect(blocksBefore("follow", -1)).toBe(0);
  });
});

/**
 * The blocks of the listening microphone (plan phase 6B, § 6): 80 ms of PCM16 at 16 kHz, 1280
 * samples each. A bounded buffer keeps the newest ones, so the memory is fixed: 2 s while the page
 * waits for the phrase, 32 s at most for one order. Pure: no browser here.
 */

/** Samples in one block: 80 ms at 16 kHz. */
export const BLOCK_SAMPLES = 1280;
/** The rate of the blocks, the rate of the speech model. */
export const LISTEN_RATE = 16000;
/** 2 s of blocks kept before the phrase is heard (the recording starts with them). */
export const PRE_ROLL_BLOCKS = 25;
/** 1 s before a speech start (follow-up): 13 blocks are 1.04 s. */
export const FOLLOW_PRE_BLOCKS = 13;
/**
 * What is kept when the phrase interrupts Jarvis: 160 ms. Measured from 0 to 320 ms, the orders come
 * out alike, at most with one stray word in front; with 0 ms the first word of an order was cut once.
 */
export const INTERRUPT_PRE_BLOCKS = 2;
/** "Hey Jarvis" takes about 1 s: with less quiet than this before it is heard, part of it is under Jarvis's voice. */
const PHRASE_BLOCKS = 14;
/** The most an order keeps in memory: 32 s. */
export const MAX_ORDER_BLOCKS = 400;
/** The longest order the transcription takes: 30 s; the start is cut when more is kept. */
export const LIMIT_BLOCKS = 375;

export interface BlockBuffer {
  push(block: Int16Array): void;
  /** The last `n` blocks (fewer when there are fewer), oldest first. */
  tail(n: number): Int16Array[];
  size(): number;
  clear(): void;
}

/**
 * How many blocks before now go into an order. `quiet` is how many whole blocks came since Jarvis
 * last sounded (-1 while it sounds): the microphone has no echo filter (D-126), so what came before
 * holds its voice, and the transcription would add its words to the order.
 */
export function blocksBefore(source: "wake" | "follow", quiet: number): number {
  if (source === "follow") {
    return Math.max(0, Math.min(FOLLOW_PRE_BLOCKS, quiet));
  }
  return quiet < PHRASE_BLOCKS ? INTERRUPT_PRE_BLOCKS : Math.min(PRE_ROLL_BLOCKS, quiet);
}

/** A buffer of the newest blocks: pushing past `maxBlocks` drops the oldest. */
export function createBlockBuffer(maxBlocks: number): BlockBuffer {
  let blocks: Int16Array[] = [];
  return {
    push(block: Int16Array): void {
      blocks.push(block);
      if (blocks.length > maxBlocks) {
        blocks = blocks.slice(blocks.length - maxBlocks);
      }
    },
    tail(n: number): Int16Array[] {
      return blocks.slice(Math.max(0, blocks.length - n));
    },
    size(): number {
      return blocks.length;
    },
    clear(): void {
      blocks = [];
    },
  };
}

/** Joins PCM16 blocks into float samples from -1 to 1, in order. */
export function blocksToSamples(blocks: readonly Int16Array[]): Float32Array {
  const total = blocks.reduce((count, block) => count + block.length, 0);
  const samples = new Float32Array(total);
  let offset = 0;
  for (const block of blocks) {
    for (let index = 0; index < block.length; index += 1) {
      samples[offset + index] = (block[index] ?? 0) / 32768;
    }
    offset += block.length;
  }
  return samples;
}

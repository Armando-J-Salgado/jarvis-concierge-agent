// The AudioWorklet of the listening microphone (plan phase 6B, § 6, D-126). It runs on the audio
// thread: it takes the device's own rate (never a 16 kHz AudioContext, which loses up to a third
// of the sound), low-pass filters and resamples to 16 kHz in one step, and posts blocks of 80 ms
// (1280 PCM16 samples) to the page. It writes nothing to its output, so the microphone never
// reaches the speakers. Loaded as a file (`?url&no-inline`): the CSP forbids blob: and data: scripts.
// Based on tools/spikes/wake/worklet.js, measured with the user's microphone.

const OUT = 16000;
const HALF = 32; // filter taps on each side of the sample
const PHASES = 64;
const BLOCK = 1280;

class WakeBlocks extends AudioWorkletProcessor {
  constructor() {
    super();
    this.step = sampleRate / OUT;
    const cut = Math.min(1, (0.9 * OUT) / sampleRate);
    this.kernels = Array.from({ length: PHASES }, (_, phase) => {
      const kernel = new Float32Array(2 * HALF);
      let sum = 0;
      for (let i = 0; i < 2 * HALF; i += 1) {
        const x = i - HALF + 1 - phase / PHASES;
        const sinc = x === 0 ? 1 : Math.sin(Math.PI * cut * x) / (Math.PI * cut * x);
        kernel[i] = sinc * (0.5 + 0.5 * Math.cos((Math.PI * x) / (HALF + 1)));
        sum += kernel[i];
      }
      return kernel.map((value) => value / sum);
    });
    this.input = new Float32Array(2 * HALF + 256);
    this.held = 0;
    this.at = 0;
    this.block = new Int16Array(BLOCK);
    this.used = 0;
    this.silence = new Float32Array(128);
  }

  process(inputs) {
    let channel = inputs[0] && inputs[0][0];
    if (!channel) {
      // No input for this moment: silence keeps the time going, so the blocks stay in step.
      channel = this.silence;
    }
    this.input.set(channel, this.held);
    this.held += channel.length;
    while (Math.floor(this.at) + 2 * HALF <= this.held) {
      const start = Math.floor(this.at);
      const kernel = this.kernels[Math.floor((this.at - start) * PHASES)];
      let value = 0;
      for (let i = 0; i < 2 * HALF; i += 1) {
        value += kernel[i] * this.input[start + i];
      }
      this.push(value);
      this.at += this.step;
    }
    const drop = Math.min(Math.floor(this.at), this.held);
    this.input.copyWithin(0, drop, this.held);
    this.held -= drop;
    this.at -= drop;
    return true;
  }

  push(value) {
    this.block[this.used] = Math.max(-1, Math.min(1, value)) * 32767;
    this.used += 1;
    if (this.used === BLOCK) {
      const out = this.block.slice(0);
      this.port.postMessage(out.buffer, [out.buffer]);
      this.used = 0;
    }
  }
}

registerProcessor("wake-blocks", WakeBlocks);

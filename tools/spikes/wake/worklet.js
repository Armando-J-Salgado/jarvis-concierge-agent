// Throwaway spike: brings the microphone from the rate of the device to 16 kHz (low-pass filter
// and resampling in one step) and joins it into blocks of 80 ms (1280 samples, int16).
const OUT = 16000;
const HALF = 32; // filter taps at each side
const PHASES = 64;

class Blocks extends AudioWorkletProcessor {
  constructor() {
    super();
    this.step = sampleRate / OUT;
    const cut = Math.min(1, (0.9 * OUT) / sampleRate); // 7.2 kHz, as a part of the input band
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
    this.at = 0; // where the next output sample falls, in input samples
    this.block = new Int16Array(1280);
    this.used = 0;
    this.missing = 0;
    this.first = -1;
    this.silence = new Float32Array(128);
  }

  process(inputs) {
    if (this.first < 0) this.first = currentFrame;
    let channel = inputs[0] && inputs[0][0];
    if (!channel) {
      // The browser gave no input for this moment: silence takes its place, so the time holds.
      this.missing += 128;
      channel = this.silence;
    }
    this.input.set(channel, this.held);
    this.held += channel.length;
    while (Math.floor(this.at) + 2 * HALF <= this.held) {
      const start = Math.floor(this.at);
      const kernel = this.kernels[Math.floor((this.at - start) * PHASES)];
      let value = 0;
      for (let i = 0; i < 2 * HALF; i += 1) value += kernel[i] * this.input[start + i];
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
    this.block[this.used++] = Math.max(-1, Math.min(1, value)) * 32767;
    if (this.used === 1280) {
      const ms = (frames) => Math.round((1000 * frames) / sampleRate);
      this.port.postMessage({ pcm: this.block.slice(0), missing: ms(this.missing), elapsed: ms(currentFrame + 128 - this.first) });
      this.used = 0;
    }
  }
}
registerProcessor("blocks", Blocks);

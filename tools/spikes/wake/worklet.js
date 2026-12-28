// Throwaway spike: joins the microphone into blocks of 80 ms (1280 samples at 16 kHz, int16).
class Blocks extends AudioWorkletProcessor {
  constructor() {
    super();
    this.block = new Int16Array(1280);
    this.used = 0;
  }
  process(inputs) {
    const channel = inputs[0] && inputs[0][0];
    if (channel) {
      for (const sample of channel) {
        this.block[this.used++] = Math.max(-1, Math.min(1, sample)) * 32767;
        if (this.used === 1280) {
          this.port.postMessage(this.block.slice(0));
          this.used = 0;
        }
      }
    }
    return true;
  }
}
registerProcessor("blocks", Blocks);

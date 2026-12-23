// The AudioWorklet that carries the microphone to the page (plan phase 6, feature 3).
// It runs on the audio thread: for every block of 128 samples it posts a copy of the first
// channel to the page, which keeps the recording. It writes nothing to its output, so the
// microphone never reaches the speakers. Loaded as a file (`?url&no-inline`): the CSP forbids
// blob: and data: scripts.

class CaptureProcessor extends AudioWorkletProcessor {
  process(inputs) {
    const channel = inputs[0] && inputs[0][0];
    if (channel) {
      const block = channel.slice(0);
      this.port.postMessage(block, [block.buffer]);
    }
    return true;
  }
}

registerProcessor("capture-worklet", CaptureProcessor);

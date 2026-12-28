/** The browser could not decode a WAV recording: the speaker skips that sentence (plan phase 6). */
export class AudioDecodeError extends Error {
  constructor() {
    super("audio could not be decoded");
    this.name = "AudioDecodeError";
  }
}

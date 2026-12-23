import { describe, expect, it } from "vitest";
import { encodeWav } from "./wav";

function text(view: DataView, offset: number, length: number): string {
  return String.fromCharCode(...Array.from({ length }, (_, i) => view.getUint8(offset + i)));
}

describe("encodeWav", () => {
  it("writes a 44-byte PCM16 mono header with the sample rate", () => {
    const wav = encodeWav(new Float32Array(4), 16000);
    const view = new DataView(wav);

    expect(wav.byteLength).toBe(44 + 8);
    expect(text(view, 0, 4)).toBe("RIFF");
    expect(view.getUint32(4, true)).toBe(36 + 8);
    expect(text(view, 8, 4)).toBe("WAVE");
    expect(text(view, 12, 4)).toBe("fmt ");
    expect(view.getUint16(20, true)).toBe(1);
    expect(view.getUint16(22, true)).toBe(1);
    expect(view.getUint32(24, true)).toBe(16000);
    expect(view.getUint32(28, true)).toBe(32000);
    expect(view.getUint16(32, true)).toBe(2);
    expect(view.getUint16(34, true)).toBe(16);
    expect(text(view, 36, 4)).toBe("data");
    expect(view.getUint32(40, true)).toBe(8);
  });

  it("writes the samples as signed 16-bit values and clips them to [-1, 1]", () => {
    const wav = encodeWav(new Float32Array([0, 1, -1, 2, -3, 0.5]), 16000);
    const view = new DataView(wav);

    const samples = [0, 1, 2, 3, 4, 5].map((i) => view.getInt16(44 + i * 2, true));
    expect(samples).toEqual([0, 32767, -32768, 32767, -32768, 16383]);
  });
});

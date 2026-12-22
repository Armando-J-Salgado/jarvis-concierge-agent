import { describe, expect, it } from "vitest";
import { parseNewsData } from "./model";

describe("parseNewsData", () => {
  it("reads the topics in the order received, with their headlines", () => {
    const data = parseNewsData({
      updated_at: "2026-12-22T21:00:00+00:00",
      topics: [
        {
          name: "Tennis",
          error: null,
          headlines: [{ title: "Placeholder headline one", url: "https://www.example.com/a", source: "example.com" }],
        },
        { name: "Technology", error: null, headlines: [] },
      ],
    });

    expect(data.updated_at).toBe("2026-12-22T21:00:00+00:00");
    expect(data.topics.map((t) => t.name)).toEqual(["Tennis", "Technology"]);
    expect(data.topics[0]?.headlines).toEqual([
      { title: "Placeholder headline one", url: "https://www.example.com/a", source: "example.com" },
    ]);
  });

  it("keeps the error of a topic and shows it without headlines", () => {
    const data = parseNewsData({
      topics: [{ name: "Video games", error: "read_failed", headlines: [] }],
    });

    expect(data.topics).toEqual([{ name: "Video games", error: "read_failed", headlines: [] }]);
  });

  it("drops malformed headlines and topics one by one", () => {
    const data = parseNewsData({
      topics: [
        {
          name: "Tennis",
          error: null,
          headlines: [
            { title: "ok", url: "https://example.com/ok", source: "example.com" },
            { title: "no url", source: "example.com" },
            "a string",
            { title: 5, url: "https://example.com", source: "example.com" },
          ],
        },
        { error: null, headlines: [] },
        42,
      ],
    });

    expect(data.topics.map((t) => t.name)).toEqual(["Tennis"]);
    expect(data.topics[0]?.headlines.map((h) => h.title)).toEqual(["ok"]);
  });

  it("reads anything that is not an object as a panel that was never read", () => {
    expect(parseNewsData(null)).toEqual({ updated_at: null, topics: [] });
    expect(parseNewsData("oops")).toEqual({ updated_at: null, topics: [] });
    expect(parseNewsData({ topics: "nope" })).toEqual({ updated_at: null, topics: [] });
  });

  it("reads an error that is not text as no error", () => {
    const data = parseNewsData({ topics: [{ name: "A", error: 7, headlines: [] }] });

    expect(data.topics[0]?.error).toBeNull();
  });
});

import { describe, expect, it } from "vitest";
import { fmtClock, fmtDur, stripStops } from "./format";

describe("format helpers", () => {
  it("formats clocks and durations", () => {
    expect(fmtClock(25.5)).toBe("00:25");
    expect(fmtDur(54.96)).toBe("0:55");
  });

  it("strips full stops and purnabiram", () => {
    expect(stripStops("hello.")).toBe("hello");
    expect(stripStops("नमस्ते।")).toBe("नमस्ते");
  });
});

import { describe, expect, it } from "vitest";
import { formatBytes, formatDuration, mergeSubsetOrder } from "./utils";
import { categoryFolder, CATEGORY_ORDER } from "./types";

describe("mergeSubsetOrder", () => {
  it("reorders only the visible subset and keeps other slots", () => {
    expect(mergeSubsetOrder(["a", "b", "c", "d", "e"], ["d", "b"])).toEqual(["a", "d", "c", "b", "e"]);
  });
  it("is identity for unchanged order", () => {
    expect(mergeSubsetOrder(["a", "b", "c"], ["a", "b", "c"])).toEqual(["a", "b", "c"]);
  });
});

describe("formatters", () => {
  it("formats bytes", () => {
    expect(formatBytes(512)).toBe("512 B");
    expect(formatBytes(1536)).toBe("1.5 KB");
    expect(formatBytes(null)).toBe("–");
  });
  it("formats durations", () => {
    expect(formatDuration(65)).toBe("1:05");
  });
  it("maps categories to export folders", () => {
    expect(categoryFolder("main_gallery")).toBe("Images/Product_Gallery");
    expect(categoryFolder("description")).toBe("Images/A+_Content/Product_Description_Images");
    expect(categoryFolder("aplus")).toBe("Images/A+_Content");
    expect(CATEGORY_ORDER[0]).toBe("main_gallery");
  });
});

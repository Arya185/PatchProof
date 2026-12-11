import { describe, expect, it } from "vitest";
import { SCENES, barWidth, clampScene, keyToAction, parseScene, pct, ratio, sceneHash, signed, splitResources, stepScene } from "./finalistLogic";

describe("formatting helpers", () => {
  it("pct/ratio/signed/barWidth keep denominators explicit and bounded", () => {
    expect(pct(390, 28994, 2)).toBe("1.35%"); expect(pct(1, 0)).toBe("n/a"); expect(ratio(5, 6)).toBe("5 / 6"); expect(signed(0.0590277)).toBe("+0.059"); expect(signed(-0.0784722)).toBe("-0.078");
    expect(barWidth(2, 6)).toBeCloseTo(33.33, 1); expect(barWidth(9, 6)).toBe(100); expect(barWidth(-1, 6)).toBe(0); expect(barWidth(1, 0)).toBe(0);
  });
});

describe("resource separation", () => {
  const r = { authorized: [{ phase: "Phase 9.2", credits: 1417 }, { phase: "Phase 9.3", credits: 1866 }, { phase: "Phase 9.2B", credits: 1346 }], authorized_total: 4629, unauthorized_incident: 1263, total_including_incident: 5892 };
  it("never merges the incident into the authorized total", () => {
    const s = splitResources(r); expect(s.authorized).toBe(4629); expect(s.incident).toBe(1263); expect(s.total).toBe(5892); expect(s.consistent).toBe(true);
  });
  it("flags an inconsistent record", () => { expect(splitResources({ ...r, authorized_total: 4000 }).consistent).toBe(false); });
});

describe("presentation navigation", () => {
  it("has the seven required scenes in order", () => {
    expect(SCENES.map((s) => s.id)).toEqual(["problem", "solution", "workflow", "innovation", "superlinked", "realworld", "closing"]);
  });
  it("steps and clamps without wrapping", () => {
    expect(stepScene(0, "prev")).toBe(0); expect(stepScene(6, "next")).toBe(6); expect(stepScene(2, "next")).toBe(3); expect(stepScene(3, "prev")).toBe(2); expect(stepScene(3, "first")).toBe(0); expect(stepScene(3, "last")).toBe(6);
    expect(clampScene(99)).toBe(6); expect(clampScene(-4)).toBe(0); expect(clampScene(Number.NaN)).toBe(0);
  });
  it("maps keys and ignores others", () => {
    expect(keyToAction("ArrowRight")).toBe("next"); expect(keyToAction("ArrowLeft")).toBe("prev"); expect(keyToAction("Escape")).toBe("exit"); expect(keyToAction("Home")).toBe("first"); expect(keyToAction("End")).toBe("last"); expect(keyToAction("x")).toBeNull();
  });
  it("parses and builds scene hashes (1-based) and rejects other routes", () => {
    expect(parseScene("#/present")).toBe(0); expect(parseScene("#/present/4")).toBe(3); expect(parseScene("#/present/99")).toBe(6); expect(parseScene("#/research")).toBeNull(); expect(parseScene("#/present/x")).toBeNull(); expect(sceneHash(0)).toBe("#/present/1"); expect(sceneHash(6)).toBe("#/present/7");
  });
});

import { describe, expect, it } from "vitest";
import { classifyStatus, ecvInfo, fmtDuration, fmtNum, lastSeq, mergeEvents, outcomeInfo, parseDiff, isTerminal, isActive } from "./logic";

const ev = (seq: number) => ({ seq, type: "t", at: null, data: {} });

describe("outcome and decision presentation", () => {
  it("never styles ABSTAIN as success", () => {
    expect(ecvInfo("ABSTAIN").tone).toBe("warning");
    expect(ecvInfo("REJECT").tone).toBe("danger");
    expect(ecvInfo("ACCEPT").tone).toBe("success");
    expect(ecvInfo("NOT_RUN").label).toBe("NOT RUN");
    expect(ecvInfo(null).label).toBe("Not available");
  });
  it("keeps outcome vocabulary distinct", () => {
    expect(outcomeInfo("REPAIR_SUCCESS_UNCERTIFIED").tone).toBe("warning");
    expect(outcomeInfo("CANDIDATE_UNCERTIFIED").tone).toBe("warning");
    expect(outcomeInfo("NO_CANDIDATE").tone).toBe("neutral");
    expect(outcomeInfo("PROVIDER_FAILURE").tone).toBe("danger");
    expect(outcomeInfo(null).label).toBe("Not available");
  });
  it("treats missing values as unavailable, never zero", () => {
    expect(fmtNum(null)).toBe("Not available");
    expect(fmtNum(0)).toBe("0");
    expect(fmtDuration(undefined)).toBe("Not available");
    expect(fmtDuration(29.249)).toBe("29.2 s");
  });
});

describe("events", () => {
  it("de-duplicates, sorts and resumes", () => {
    const merged = mergeEvents([ev(1), ev(2)], [ev(2), ev(4), ev(3), ev(3)]);
    expect(merged.map((e) => e.seq)).toEqual([1, 2, 3, 4]);
    expect(lastSeq(merged)).toBe(4);
    expect(mergeEvents(merged, [ev(2), ev(4)]).length).toBe(4);
  });
  it("ignores malformed events", () => {
    expect(mergeEvents([], [{ seq: NaN } as never, null as never, ev(1)]).length).toBe(1);
  });
});

describe("states", () => {
  it("terminal vs active", () => {
    expect(isTerminal("COMPLETED") && isTerminal("FAILED") && isTerminal("CANCELLED")).toBe(true);
    expect(isTerminal("CANCELLING")).toBe(false);
    expect(isActive("REPAIRING")).toBe(true);
    expect(isActive("QUEUED")).toBe(false);
  });
});

describe("diff parsing renders text only", () => {
  it("classifies lines and keeps markup as plain text", () => {
    const d = parseDiff("diff --git a/x b/x\n--- a/x\n+++ b/x\n@@ -1 +1 @@\n-old\n+<script>alert(1)</script>\n ctx");
    expect(d.map((l) => l.kind)).toEqual(["meta", "meta", "meta", "hunk", "del", "add", "ctx"]);
    expect(d[5].text).toBe("+<script>alert(1)</script>"); // a string for React to escape; never HTML
  });
});

describe("error classification", () => {
  it("maps API failures", () => {
    expect(classifyStatus(403, "TOKEN_REQUIRED")).toBe("session");
    expect(classifyStatus(403, "ORIGIN_NOT_ALLOWED")).toBe("forbidden");
    expect(classifyStatus(429, "QUEUE_FULL")).toBe("queue_full");
    expect(classifyStatus(422, "UNSUPPORTED_ENVIRONMENT")).toBe("unsupported_environment");
    expect(classifyStatus(422, "URL_NOT_CANONICAL_GITHUB")).toBe("invalid");
    expect(classifyStatus(404, "")).toBe("not_found");
    expect(classifyStatus(409, "SNAPSHOT_DIGEST_MISMATCH")).toBe("conflict");
  });
});

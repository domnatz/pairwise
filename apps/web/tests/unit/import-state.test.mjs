import assert from "node:assert/strict";
import test from "node:test";
import {
  importState,
  isProcessing,
  stepNumber,
} from "../../src/features/imports/import-state.ts";

const bank = { source: "bank", confirmed: false };
const internal = { source: "internal", confirmed: false };
const confirmedBank = { ...bank, confirmed: true };
const confirmedInternal = { ...internal, confirmed: true };

test("an import resumes at the furthest step permitted by confirmed server data", () => {
  assert.equal(importState("draft", []).phase, "upload");
  assert.equal(importState("draft", [internal]).phase, "upload");
  assert.deepEqual(importState("draft", [internal, confirmedBank]), {
    phase: "mapping",
    allUploaded: true,
    allConfirmed: false,
    sourceToMap: "internal",
  });
  assert.equal(
    importState("draft", [confirmedInternal, bank]).sourceToMap,
    "bank",
  );
  assert.equal(
    importState("draft", [confirmedBank, confirmedInternal]).phase,
    "confirm",
  );
});

test("back navigation stays available and stale forward steps are clamped", () => {
  assert.equal(
    importState("draft", [bank, internal], "upload").phase,
    "upload",
  );
  assert.equal(
    importState("draft", [bank, internal], "confirm").phase,
    "mapping",
  );
  assert.equal(importState("draft", [bank], "mapping").phase, "upload");
});

test("processing and terminal states take priority over draft navigation", () => {
  for (const status of ["queued", "running", "completed", "failed"]) {
    const { phase } = importState(status, [], "upload");
    assert.equal(phase, status);
    assert.equal(stepNumber[phase], 4);
    assert.equal(
      isProcessing(phase),
      status === "queued" || status === "running",
    );
  }
});

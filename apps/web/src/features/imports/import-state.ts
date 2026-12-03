import type { Schema } from "@/lib/api";

type RunState = Schema["RunView"]["status"];
type Source = Schema["ImportView"]["source"];
type SourceStatus = Pick<Schema["ImportView"], "source" | "confirmed">;

export type ImportStep = "upload" | "mapping" | "confirm";
export type ImportPhase = ImportStep | Exclude<RunState, "draft">;

export const stepNumber = {
  upload: 2,
  mapping: 3,
  confirm: 4,
  queued: 4,
  running: 4,
  failed: 4,
  completed: 4,
} as const satisfies Record<ImportPhase, number>;

export function isProcessing(phase: ImportPhase) {
  return phase === "queued" || phase === "running";
}

export function importState(
  status: RunState,
  imports: readonly SourceStatus[],
  requested: ImportStep | null = null,
) {
  const bank = imports.find((item) => item.source === "bank");
  const internal = imports.find((item) => item.source === "internal");
  const allUploaded = Boolean(bank && internal);
  const allConfirmed = Boolean(bank?.confirmed && internal?.confirmed);
  const furthest = allConfirmed
    ? "confirm"
    : allUploaded
      ? "mapping"
      : "upload";
  const draftPhase =
    requested && stepNumber[requested] <= stepNumber[furthest]
      ? requested
      : furthest;
  const phase: ImportPhase = status === "draft" ? draftPhase : status;
  const sourceToMap: Source =
    bank && !bank.confirmed
      ? "bank"
      : internal && !internal.confirmed
        ? "internal"
        : "bank";
  return { phase, allUploaded, allConfirmed, sourceToMap };
}

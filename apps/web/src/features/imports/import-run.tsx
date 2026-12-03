"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  CloudArrowUpIcon,
  TableCellsIcon,
  TrashIcon,
} from "@heroicons/react/24/outline";
import { useCallback, useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { Badge, Empty, Feedback, Loading } from "@/components/ui/feedback";
import { Modal } from "@/components/ui/modal";
import { api, message, read, type Schema } from "@/lib/api";
import { money } from "@/lib/format";
import { useQuery } from "@/lib/use-query";
import { useWorkspace } from "../shell";
import {
  importState,
  isProcessing,
  stepNumber,
  type ImportStep,
} from "./import-state";
import { MappingEditor } from "./mapping";
import { Steps } from "./steps";

const sources = ["bank", "internal"] as const;
type Source = (typeof sources)[number];
const sourceLabel = { bank: "Bank transactions", internal: "Internal records" };

export function ImportRun({ id }: { id: string }) {
  const { workspace } = useWorkspace();
  const router = useRouter();
  const [chosenStep, setStep] = useState<ImportStep | null>(null);
  const [selectedSource, setSource] = useState<Source | null>(null);
  const [ack, setAck] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState("");
  const [deletion, setDeletion] = useState(false);
  const [removal, setRemoval] = useState<Schema["ImportView"] | null>(null);
  const requestKey = useRef<string | null>(null);
  const query = useQuery(
    useCallback(
      async (signal) =>
        read(
          await api.GET("/v1/runs/{run_id}", {
            params: { path: { run_id: id } },
            signal,
          }),
        ),
      [id],
    ),
  );
  const data = query.data;
  const current = data?.run.status;
  const state = importState(
    current ?? "draft",
    data?.imports ?? [],
    chosenStep,
  );
  const polling = isProcessing(state.phase);
  const { reload, loading } = query;
  useEffect(() => {
    if (!polling || loading) return;
    const timer = setTimeout(reload, 1500);
    return () => clearTimeout(timer);
  }, [polling, loading, reload]);

  async function perform(key: string, action: () => Promise<void>) {
    setError(null);
    setNotice("");
    setBusy(key);
    try {
      await action();
    } catch (cause) {
      setError(message(cause));
    } finally {
      setBusy(null);
    }
  }

  function sendFile(which: Source, file?: File) {
    if (!file || busy) return;
    void perform(which, async () => {
      const form = new FormData();
      form.set("file", file);
      const stored = read(
        await api.POST("/v1/runs/{run_id}/imports/{source}", {
          params: { path: { run_id: id, source: which } },
          body: { file: file.name },
          bodySerializer: () => form,
        }),
      );
      if (stored.duplicate)
        setNotice(
          "This file has the same fingerprint as a source already in the run.",
        );
      setStep("upload");
      setSource(which);
      reload();
    });
  }

  function execute() {
    void perform("execute", async () => {
      requestKey.current ??= crypto.randomUUID();
      read(
        await api.POST("/v1/runs/{run_id}/execute", {
          params: { path: { run_id: id } },
          body: {
            idempotency_key: requestKey.current,
            acknowledge_exclusions: ack,
          },
        }),
      );
      requestKey.current = null;
      reload();
    });
  }

  function removeSource() {
    if (!removal) return;
    void perform("remove", async () => {
      read(
        await api.DELETE("/v1/imports/{batch_id}", {
          params: { path: { batch_id: removal.id } },
        }),
      );
      setRemoval(null);
      reload();
    });
  }

  if (query.error)
    return (
      <div className="stack">
        <Feedback error={query.error} />
        <div>
          <Button onClick={reload}>Retry</Button>
        </div>
      </div>
    );
  if (!data) return <Loading text="Loading import…" />;
  const owner = workspace.role === "owner";
  const { phase, allUploaded, allConfirmed, sourceToMap } = state;
  const source = selectedSource ?? sourceToMap;
  const selected = data.imports.find((item) => item.source === source);
  const confirmed = () => {
    if (data.imports.some((item) => item.source !== source && !item.confirmed))
      setSource(source === "bank" ? "internal" : "bank");
    else if (allUploaded) setStep("confirm");
    reload();
  };

  return (
    <div className="stack">
      <div className="page-title">
        <div>
          <Link className="text-link small" href="/dashboard">
            Overview
          </Link>
          <h1>{data.run.name}</h1>
          <p>
            {data.run.currency} · {data.run.tolerance}-day matching tolerance
          </p>
        </div>
        <div className="actions">
          <Badge state={data.run.status} />
          {owner && !polling && (
            <Button variant="outline" onClick={() => setDeletion(true)}>
              <TrashIcon width={16} height={16} />
              Delete run
            </Button>
          )}
        </div>
      </div>
      <Steps active={stepNumber[phase]} />
      <Feedback error={!deletion && !removal ? error : null} />
      {notice && (
        <p className="notice" role="status">
          {notice}
        </p>
      )}
      {current !== "draft" || !owner ? (
        <section className="panel panel-pad stack">
          <h2>Processing status</h2>
          <div aria-live="polite">
            <Badge state={data.run.status} />
          </div>
          {polling && (
            <Loading
              text={
                current === "queued"
                  ? "Waiting for the matching worker…"
                  : "Comparing bank and internal records…"
              }
            />
          )}
          {current === "failed" && (
            <>
              <Feedback error={data.run.error} />
              {owner && (
                <div>
                  <Button disabled={Boolean(busy)} onClick={execute}>
                    Retry reconciliation
                  </Button>
                </div>
              )}
            </>
          )}
          {current === "completed" && (
            <div>
              <Button asChild>
                <Link href={"/runs/" + id + "/reconcile"}>Open workspace</Link>
              </Button>
            </div>
          )}
          {current === "draft" && (
            <p className="muted">The owner is preparing the sources.</p>
          )}
        </section>
      ) : phase === "upload" ? (
        <section className="panel panel-pad stack">
          <div>
            <h2>Upload source files</h2>
            <p className="muted small">
              CSV or XLSX. Up to 20 MB and 100,000 rows per source by default.
            </p>
          </div>
          <div className="grid-2">
            {sources.map((which) => {
              const batch = data.imports.find((item) => item.source === which);
              return (
                <div className="stack" key={which}>
                  <label
                    className="upload-zone"
                    onDragOver={(event) => event.preventDefault()}
                    onDrop={(event) => {
                      event.preventDefault();
                      sendFile(which, event.dataTransfer.files[0]);
                    }}
                  >
                    {batch ? (
                      <TableCellsIcon width={24} height={24} aria-hidden />
                    ) : (
                      <CloudArrowUpIcon width={24} height={24} aria-hidden />
                    )}
                    {sourceLabel[which]}
                    <input
                      aria-label={sourceLabel[which]}
                      type="file"
                      accept=".csv,.xlsx"
                      disabled={Boolean(busy)}
                      onChange={(event) => {
                        sendFile(which, event.target.files?.[0]);
                        event.target.value = "";
                      }}
                    />
                    <span className="small muted">
                      {busy === which
                        ? "Uploading…"
                        : batch
                          ? batch.filename
                          : "Choose a file or drop it here"}
                    </span>
                  </label>
                  {batch && (
                    <div className="between">
                      <span className="small muted">
                        {Math.ceil(batch.size / 1024)} KB ·{" "}
                        {batch.confirmed ? "Confirmed" : "Uploaded"}
                      </span>
                      <Button
                        variant="ghost"
                        onClick={() => setRemoval(batch)}
                        disabled={Boolean(busy)}
                      >
                        Remove {which} file
                      </Button>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
          <div>
            <Button
              disabled={!allUploaded || Boolean(busy)}
              onClick={() => {
                setSource(sourceToMap);
                setStep("mapping");
              }}
            >
              Continue to mapping
            </Button>
          </div>
        </section>
      ) : phase === "mapping" ? (
        <section className="panel">
          <div className="panel-heading">
            <h2>Map and validate</h2>
            <p>Verify the fields and normalized values for both sources.</p>
          </div>
          <div className="tabs" aria-label="Import sources">
            {sources.map((which) => (
              <button
                type="button"
                key={which}
                aria-pressed={source === which}
                onClick={() => setSource(which)}
              >
                {sourceLabel[which]}
                {data.imports.some(
                  (item) => item.source === which && item.confirmed,
                )
                  ? " ✓"
                  : ""}
              </button>
            ))}
          </div>
          <div className="panel-pad stack">
            {selected ? (
              <>
                <div className="row">
                  <strong>{selected.filename}</strong>
                  {selected.confirmed && <Badge state="confirmed" />}
                </div>
                <MappingEditor
                  key={selected.id}
                  batch={selected}
                  onConfirm={confirmed}
                />
              </>
            ) : (
              <Empty title="Source file required">
                Return to upload and add this source.
              </Empty>
            )}
            <div className="actions">
              <Button variant="outline" onClick={() => setStep("upload")}>
                Back to upload
              </Button>
              {allConfirmed && (
                <Button onClick={() => setStep("confirm")}>
                  Continue to confirmation
                </Button>
              )}
            </div>
          </div>
        </section>
      ) : (
        <section className="panel panel-pad stack">
          <div>
            <h2>Confirm and run</h2>
            <p className="muted small">
              The sources become read-only when you submit the run.
            </p>
          </div>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Source</th>
                  <th>File</th>
                  <th>Eligible</th>
                  <th>Excluded</th>
                  <th>Inflow / outflow</th>
                  <th>Import status</th>
                </tr>
              </thead>
              <tbody>
                {data.imports.map((item) => {
                  const totals = data.summary[item.source];
                  return (
                    <tr key={item.id}>
                      <td>{sourceLabel[item.source]}</td>
                      <td>{item.filename}</td>
                      <td>{item.confirmed ? totals?.eligible : "—"}</td>
                      <td>{item.confirmed ? totals?.excluded : "—"}</td>
                      <td>
                        {item.confirmed
                          ? money(totals?.inflow) +
                            " / " +
                            money(totals?.outflow)
                          : "—"}
                      </td>
                      <td>
                        <Badge state={item.confirmed ? "confirmed" : "draft"} />
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <p className="small">
            <strong>{data.run.currency}</strong> · {data.run.tolerance} calendar
            day(s) · Algorithm {data.run.algorithm}
          </p>
          <label className="check">
            <input
              type="checkbox"
              checked={ack}
              onChange={(event) => setAck(event.target.checked)}
            />
            I have reviewed both import previews and acknowledge any excluded
            rows.
          </label>
          <div className="actions">
            <Button variant="outline" onClick={() => setStep("mapping")}>
              Back to mapping
            </Button>
            <Button
              disabled={!allConfirmed || !ack || Boolean(busy)}
              onClick={execute}
            >
              Run reconciliation
            </Button>
          </div>
        </section>
      )}
      {removal && (
        <Modal
          title="Remove source file"
          close={() => {
            if (!busy) {
              setRemoval(null);
              setError(null);
            }
          }}
        >
          <div className="stack">
            <p>
              This removes {removal.filename}, its mapping, and its confirmed
              rows from the draft.
            </p>
            <Feedback error={error} />
            <div className="actions">
              <Button
                variant="outline"
                onClick={() => {
                  setRemoval(null);
                  setError(null);
                }}
                disabled={Boolean(busy)}
              >
                Cancel
              </Button>
              <Button
                variant="danger"
                onClick={removeSource}
                disabled={Boolean(busy)}
              >
                Remove file
              </Button>
            </div>
          </div>
        </Modal>
      )}
      {deletion && (
        <Modal
          title="Delete reconciliation run"
          close={() => {
            if (!busy) {
              setDeletion(false);
              setError(null);
            }
          }}
        >
          <div className="stack">
            <p>
              This permanently deletes the run, source files, results, and
              detailed audit history. The workspace retains a minimal deletion
              event.
            </p>
            <Feedback error={error} />
            <div className="actions">
              <Button
                variant="outline"
                onClick={() => {
                  setDeletion(false);
                  setError(null);
                }}
                disabled={Boolean(busy)}
              >
                Cancel
              </Button>
              <Button
                variant="danger"
                disabled={Boolean(busy)}
                onClick={() =>
                  perform("delete", async () => {
                    read(
                      await api.DELETE("/v1/runs/{run_id}", {
                        params: { path: { run_id: id } },
                      }),
                    );
                    router.push("/dashboard");
                  })
                }
              >
                Delete run
              </Button>
            </div>
          </div>
        </Modal>
      )}
    </div>
  );
}

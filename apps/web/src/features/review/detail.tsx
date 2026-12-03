"use client";

import {
  useCallback,
  useEffect,
  useId,
  useRef,
  useState,
  type FormEvent,
} from "react";
import { XMarkIcon } from "@heroicons/react/24/outline";
import { Button } from "@/components/ui/button";
import { Badge, Empty, Feedback, Loading } from "@/components/ui/feedback";
import { Modal } from "@/components/ui/modal";
import { Pagination } from "@/components/ui/pagination";
import { ApiError, api, message, read, type Schema } from "@/lib/api";
import { exceptionLabels, label, money, stamp } from "@/lib/format";
import { useQuery } from "@/lib/use-query";

type Row = Schema["RecordView"];
type Action = Schema["Decision"]["action"];
type Intent = { action: Action; id: string; other: Row };
const actions: Record<Action, string> = {
  approve: "Approve match",
  reject: "Reject suggestion",
  link: "Link records",
  undo: "Undo match",
};

export function Comparison({
  record,
  other,
  showIds = false,
}: {
  record: Row;
  other: Row;
  showIds?: boolean;
}) {
  const bank = record.source === "bank" ? record : other;
  const internal = record.source === "internal" ? record : other;
  const rows = [
    ...(showIds ? [["Record ID", bank.id, internal.id]] : []),
    ["Source row", bank.row_number, internal.row_number],
    ["Reference", bank.reference, internal.reference],
    ["Description", bank.description, internal.description],
    ["Date", bank.transaction_date, internal.transaction_date],
    [
      "Amount",
      money(bank.amount, bank.currency),
      money(internal.amount, internal.currency),
    ],
    ["Direction", bank.direction, internal.direction],
  ];
  return (
    <table className="compare">
      <thead>
        <tr>
          <th>Field</th>
          <th>Bank</th>
          <th>Internal</th>
        </tr>
      </thead>
      <tbody>
        {rows.map(([key, a, b]) => (
          <tr key={key}>
            <th scope="row">{key}</th>
            <td>{a || "—"}</td>
            <td>{b || "—"}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export function ReviewDetail({
  run,
  selected,
  onClose,
  onChange,
}: {
  run: Schema["RunView"];
  selected: string;
  onClose: () => void;
  onChange: (notice: string) => void;
}) {
  const [candidateId, setCandidateId] = useState("");
  const [intent, setIntent] = useState<Intent | null>(null);
  const [manual, setManual] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const query = useQuery(
    useCallback(
      async (signal) =>
        read(
          await api.GET("/v1/runs/{run_id}/records/{record_id}", {
            params: { path: { run_id: run.id, record_id: selected } },
            signal,
          }),
        ),
      [run.id, selected],
    ),
  );
  const info = query.data;
  const candidate = info?.candidates.find((item) => item.id === candidateId);
  const fuzzy = info?.candidates.filter((item) => item.kind === "fuzzy");
  const mismatches = info?.candidates.filter(
    (item) => item.kind === "amount_mismatch",
  );

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!intent) return;
    const data = new FormData(event.currentTarget);
    setBusy(true);
    setError(null);
    try {
      read(
        await api.POST("/v1/runs/{run_id}/decisions", {
          params: { path: { run_id: run.id } },
          body: {
            action: intent.action,
            target_id: intent.id,
            record_id: selected,
            version: run.version,
            reason: String(data.get("reason") || ""),
          },
        }),
      );
      const notices = {
        approve: "Match approved.",
        reject: "Suggestion rejected.",
        link: "Records linked.",
        undo: "Match reversed. Both records reopened.",
      };
      setIntent(null);
      setCandidateId("");
      onChange(notices[intent.action]);
      query.reload();
    } catch (cause) {
      setError(message(cause));
      if (cause instanceof ApiError && cause.status === 409) {
        setIntent(null);
        setCandidateId("");
        onChange("");
        query.reload();
      }
    } finally {
      setBusy(false);
    }
  }

  const panelRef = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  useEffect(() => {
    const panel = panelRef.current;
    if (!panel) return;
    const mobile = window.matchMedia("(max-width: 860px)");
    function sync() {
      if (!panel) return;
      if (panel.open) panel.close();
      if (mobile.matches) panel.showModal();
      else panel.setAttribute("open", "");
    }
    sync();
    mobile.addEventListener("change", sync);
    return () => {
      mobile.removeEventListener("change", sync);
      if (panel.open) panel.close();
    };
  }, []);

  function closePanel() {
    panelRef.current?.close();
    onClose();
  }

  return (
    <dialog
      ref={panelRef}
      className="panel panel-pad review-detail open"
      aria-labelledby={titleId}
      onCancel={(event) => {
        event.preventDefault();
        event.stopPropagation();
        closePanel();
      }}
    >
      <div className="between">
        <h2 id={titleId}>Record detail</h2>
        <Button
          className="detail-close"
          variant="ghost"
          onClick={closePanel}
          aria-label="Close record details"
        >
          <XMarkIcon width={20} height={20} />
        </Button>
      </div>
      {!intent && <Feedback error={error} />}
      {query.error && (
        <>
          <Feedback error={query.error} />
          <Button variant="outline" onClick={query.reload}>
            Retry record
          </Button>
        </>
      )}
      {!info && query.loading && <Loading text="Loading record…" />}
      {info && (
        <div className="stack" style={{ marginTop: 12 }}>
          <div>
            <div className="between">
              <strong>
                {info.record.reference || "Row " + info.record.row_number}
              </strong>
              <Badge state={info.record.status} />
            </div>
            <p className="small muted">
              {info.record.description || info.filename} · Row{" "}
              {info.record.row_number}
            </p>
          </div>
          {info.record.exclusion && (
            <p className="notice warning">{info.record.exclusion}</p>
          )}
          {info.record.status !== "matched" && info.record.flags.length > 0 && (
            <p className="small muted">
              {info.record.flags
                .map((flag) => exceptionLabels[flag] ?? label(flag))
                .join(" · ")}
            </p>
          )}
          {info.counterpart && (
            <>
              <Comparison record={info.record} other={info.counterpart} />
              <p className="small muted">
                {label(info.record.method ?? "matched")} ·{" "}
                {stamp(info.decided_at ?? null)}
                {info.decision_reason && " · " + info.decision_reason}
              </p>
              {info.match_id && (
                <div>
                  <Button
                    variant="outline"
                    onClick={() => {
                      setError(null);
                      setIntent({
                        action: "undo",
                        id: info.match_id!,
                        other: info.counterpart!,
                      });
                    }}
                  >
                    Undo match
                  </Button>
                </div>
              )}
            </>
          )}
          {info.record.status !== "matched" &&
            info.record.status !== "excluded" && (
              <>
                <h3>Ranked suggestions</h3>
                {fuzzy?.length ? (
                  <fieldset className="stack" style={{ gap: 6 }}>
                    <legend className="sr-only">Select a candidate</legend>
                    {fuzzy.map((item) => (
                      <label className="candidate-choice" key={item.id}>
                        <input
                          type="radio"
                          name="candidate"
                          checked={candidateId === item.id}
                          onChange={() => setCandidateId(item.id)}
                        />
                        <span>
                          {item.counterpart.reference ||
                            item.counterpart.description ||
                            "Row " + item.counterpart.row_number}
                        </span>
                        <strong className="mono">
                          {(Number(item.score) * 100).toFixed(1)}
                        </strong>
                      </label>
                    ))}
                  </fieldset>
                ) : (
                  <p className="small muted">
                    No suggestions meet the matching threshold.
                  </p>
                )}
                {candidate?.kind === "fuzzy" && (
                  <>
                    <Comparison
                      record={info.record}
                      other={candidate.counterpart}
                    />
                    <div className="actions detail-actions">
                      <Button
                        variant="outline"
                        onClick={() => {
                          setError(null);
                          setIntent({
                            action: "reject",
                            id: candidate.id,
                            other: candidate.counterpart,
                          });
                        }}
                      >
                        Reject suggestion
                      </Button>
                      <Button
                        onClick={() => {
                          setError(null);
                          setIntent({
                            action: "approve",
                            id: candidate.id,
                            other: candidate.counterpart,
                          });
                        }}
                      >
                        Approve match
                      </Button>
                    </div>
                    <div>
                      <strong>
                        Similarity {(Number(candidate.score) * 100).toFixed(1)}{" "}
                        / 100
                      </strong>
                      <p className="small muted">
                        Heuristic score on a 0–100 scale.
                      </p>
                      <dl className="definition" style={{ marginTop: 8 }}>
                        {Object.entries(candidate.components).map(
                          ([key, value]) => (
                            <div className="contents" key={key}>
                              <dt>{label(key)}</dt>
                              <dd>{String(value)}</dd>
                            </div>
                          ),
                        )}
                      </dl>
                    </div>
                    <ul className="small muted list-disc pl-5">
                      {candidate.reasons.map((reason) => (
                        <li key={reason}>{reason}</li>
                      ))}
                    </ul>
                  </>
                )}
                {mismatches?.map((item) => (
                  <details key={item.id}>
                    <summary>
                      Amount mismatch · {item.counterpart.reference} ·{" "}
                      {money(
                        String(item.components.amount_difference),
                        info.record.currency,
                      )}
                    </summary>
                    <Comparison record={info.record} other={item.counterpart} />
                  </details>
                ))}
                <div>
                  <Button variant="outline" onClick={() => setManual(true)}>
                    Find a manual counterpart
                  </Button>
                </div>
              </>
            )}
          <details>
            <summary>Raw source row</summary>
            <p className="small muted">
              {info.filename} · Row {info.record.row_number}
            </p>
            <pre>{JSON.stringify(info.raw, null, 2)}</pre>
            <dl className="definition">
              <dt>Normalized reference</dt>
              <dd>{info.normalized_reference || "—"}</dd>
              <dt>Normalized description</dt>
              <dd>{info.normalized_description || "—"}</dd>
            </dl>
          </details>
        </div>
      )}
      {manual && info && (
        <Manual
          runId={run.id}
          record={info.record}
          close={() => setManual(false)}
          choose={(row) => {
            setManual(false);
            setError(null);
            setIntent({ action: "link", id: row.id, other: row });
          }}
        />
      )}
      {intent && info && (
        <Modal
          title={actions[intent.action]}
          close={() => {
            if (!busy) {
              setIntent(null);
              setError(null);
            }
          }}
        >
          <form className="stack" onSubmit={submit}>
            <Comparison record={info.record} other={intent.other} showIds />
            {intent.action === "undo" && (
              <p className="notice warning">
                Both records will reopen. The original approval stays in the
                audit history.
              </p>
            )}
            <label>
              {intent.action === "approve" ? "Note (optional)" : "Reason"}
              <textarea
                name="reason"
                rows={3}
                maxLength={600}
                required={intent.action !== "approve"}
              />
            </label>
            <Feedback error={error} />
            <div className="actions">
              <Button
                type="button"
                variant="outline"
                onClick={() => {
                  setIntent(null);
                  setError(null);
                }}
                disabled={busy}
              >
                Cancel
              </Button>
              <Button type="submit" disabled={busy}>
                {busy
                  ? "Saving…"
                  : "Confirm " + actions[intent.action].toLowerCase()}
              </Button>
            </div>
          </form>
        </Modal>
      )}
    </dialog>
  );
}

function Manual({
  runId,
  record,
  close,
  choose,
}: {
  runId: string;
  record: Row;
  close: () => void;
  choose: (row: Row) => void;
}) {
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const result = useQuery(
    useCallback(
      async (signal) =>
        read(
          await api.GET("/v1/runs/{run_id}/records", {
            params: {
              path: { run_id: runId },
              query: {
                eligible_for: record.id,
                search,
                page,
                source: record.source === "bank" ? "internal" : "bank",
              },
            },
            signal,
          }),
        ),
      [runId, record.id, record.source, search, page],
    ),
  );
  return (
    <Modal title="Find a manual counterpart" close={close}>
      <div className="stack">
        <p className="small muted">
          Only available records with the same amount, currency, and direction
          are shown.
        </p>
        <label>
          Search reference or description
          <input
            type="search"
            value={search}
            onChange={(event) => {
              setSearch(event.target.value);
              setPage(1);
            }}
          />
        </label>
        <Feedback error={result.error} />
        {result.error && (
          <div>
            <Button variant="outline" onClick={result.reload}>
              Retry
            </Button>
          </div>
        )}
        {result.loading ? (
          <Loading text="Looking up eligible records…" />
        ) : result.data?.items.length ? (
          <>
            <ul className="stack">
              {result.data.items.map((row) => (
                <li className="between" key={row.id}>
                  <div>
                    <strong>
                      {row.reference ||
                        row.description ||
                        "Row " + row.row_number}
                    </strong>
                    <p className="small muted">
                      {row.transaction_date} · {money(row.amount, row.currency)}
                    </p>
                  </div>
                  <Button variant="outline" onClick={() => choose(row)}>
                    Compare
                  </Button>
                </li>
              ))}
            </ul>
            <Pagination
              page={page}
              size={25}
              total={result.data.total}
              onChange={setPage}
            />
          </>
        ) : (
          !result.error && <Empty title="No eligible counterparts" />
        )}
      </div>
    </Modal>
  );
}

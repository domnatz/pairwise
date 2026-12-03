"use client";

import { useCallback, useState } from "react";
import Link from "next/link";
import { Button } from "@/components/ui/button";
import { Badge, Empty, Feedback, Loading } from "@/components/ui/feedback";
import { Modal } from "@/components/ui/modal";
import { Pagination } from "@/components/ui/pagination";
import { api, read, type Schema } from "@/lib/api";
import { coverage, label, money, stamp } from "@/lib/format";
import { useQuery } from "@/lib/use-query";
import { DashboardMetrics, Unresolved } from "../run-summary";
import { RecordTable } from "../review/record-table";
import { Comparison } from "../review/detail";
import { useWorkspace } from "../shell";
import { Download } from "./download";

const tabs = ["Summary", "Results", "Audit history"] as const;

export function Reports({ id }: { id: string }) {
  const { workspace } = useWorkspace();
  const [tab, setTab] = useState<(typeof tabs)[number]>("Summary");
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
  if (query.error)
    return (
      <div className="stack">
        <Feedback error={query.error} />
        <div>
          <Button onClick={query.reload}>Retry</Button>
        </div>
      </div>
    );
  if (!data) return <Loading />;
  const run = data.run;
  const summary = data.summary;
  const complete = run.status === "completed";
  const unresolved = [summary.bank, summary.internal].some(
    (item) => (item?.unmatched ?? 0) + (item?.needs_review ?? 0) > 0,
  );
  return (
    <div className="stack">
      <div className="page-title">
        <div>
          <Link href={"/runs/" + id + "/reconcile"} className="text-link small">
            Workspace
          </Link>
          <h1>Reports &amp; audit</h1>
          <p>
            {run.name} · {run.currency}
          </p>
        </div>
        <div className="actions">
          <Badge state={run.status} />
          {workspace.role === "owner" && (
            <Button asChild variant="outline">
              <Link href={"/runs/" + id + "/import"}>Run options</Link>
            </Button>
          )}
          {complete && (
            <>
              <Download id={id} format="csv" title="Export CSV" />
              <Download id={id} format="xlsx" title="Export XLSX" />
            </>
          )}
        </div>
      </div>
      {complete && unresolved && (
        <p className="notice warning">
          Unresolved records remain. Processing is complete and the report
          includes open exceptions.
        </p>
      )}
      <section className="panel">
        <div className="tabs" aria-label="Report sections">
          {tabs.map((item) => (
            <button
              type="button"
              key={item}
              aria-pressed={tab === item}
              onClick={() => setTab(item)}
              disabled={item === "Results" && !complete}
            >
              {item}
            </button>
          ))}
        </div>
        {tab === "Summary" && (
          <div className="panel-pad stack">
            {complete && (
              <>
                <section className="stack">
                  <div className="between">
                    <h2>Run totals</h2>
                    <span className="small">
                      Coverage {coverage(summary.coverage)}
                    </span>
                  </div>
                  <DashboardMetrics summary={summary} currency={run.currency} />
                </section>
                <SourceBreakdown summary={summary} />
                <Unresolved summary={summary} currency={run.currency} />
              </>
            )}
            <div className="grid-2">
              <section className="panel panel-pad stack">
                <h2>Run details</h2>
                <dl className="definition">
                  <dt>Currency</dt>
                  <dd>{run.currency}</dd>
                  <dt>Date range</dt>
                  <dd>
                    {run.from_date ?? "Any start"} to {run.to_date ?? "Any end"}
                  </dd>
                  <dt>Date tolerance</dt>
                  <dd>{run.tolerance} calendar days</dd>
                  <dt>Algorithm</dt>
                  <dd>{run.algorithm}</dd>
                  <dt>Completed at</dt>
                  <dd>{stamp(run.completed_at)}</dd>
                </dl>
                <details>
                  <summary>Algorithm configuration</summary>
                  <pre>{JSON.stringify(run.config, null, 2)}</pre>
                </details>
              </section>
              <section className="panel panel-pad stack">
                <h2>Sources</h2>
                {data.imports.length ? (
                  data.imports.map((item) => {
                    const totals = summary[item.source];
                    return (
                      <div key={item.id}>
                        <strong>{item.filename}</strong>
                        <p className="small muted">
                          {label(item.source)}
                          {totals &&
                            complete &&
                            " · " +
                              totals.eligible +
                              " eligible · " +
                              totals.excluded +
                              " excluded"}
                        </p>
                        {totals && complete && (
                          <p className="small">
                            Inflow {money(totals.inflow, run.currency)} ·
                            Outflow {money(totals.outflow, run.currency)}
                          </p>
                        )}
                        <p className="small muted break-all">
                          SHA-256 {item.sha256}
                        </p>
                      </div>
                    );
                  })
                ) : (
                  <p className="muted">Sources will appear after upload.</p>
                )}
              </section>
            </div>
          </div>
        )}
        {tab === "Results" && <Results id={id} />}
        {tab === "Audit history" && <Audit id={id} complete={complete} />}
      </section>
    </div>
  );
}

const countColumns = [
  ["eligible", "Eligible"],
  ["matched", "Matched"],
  ["needs_review", "Needs review"],
  ["unmatched", "Unmatched"],
  ["excluded", "Excluded"],
] as const;

function SourceBreakdown({ summary }: { summary: Schema["Summary"] }) {
  return (
    <section className="panel" aria-labelledby="source-breakdown-title">
      <div className="panel-heading">
        <h2 id="source-breakdown-title">Records by source</h2>
      </div>
      <div className="table-wrap">
        <table aria-labelledby="source-breakdown-title">
          <thead>
            <tr>
              <th scope="col">Source</th>
              {countColumns.map(([key, name]) => (
                <th key={key} scope="col" className="right">
                  {name}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {(["bank", "internal"] as const).map((source) => (
              <tr key={source}>
                <th scope="row">{label(source)}</th>
                {countColumns.map(([key]) => (
                  <td key={key} className="right mono">
                    {summary[source]?.[key] ?? 0}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function Results({ id }: { id: string }) {
  const [source, setSource] = useState<"bank" | "internal">("bank");
  const [page, setPage] = useState(1);
  const [selected, select] = useState("");
  const query = useQuery(
    useCallback(
      async (signal) =>
        read(
          await api.GET("/v1/runs/{run_id}/records", {
            params: { path: { run_id: id }, query: { source, page } },
            signal,
          }),
        ),
      [id, source, page],
    ),
  );
  const info = useQuery(
    useCallback(
      async (signal) =>
        read(
          await api.GET("/v1/runs/{run_id}/records/{record_id}", {
            params: { path: { run_id: id, record_id: selected } },
            signal,
          }),
        ),
      [id, selected],
    ),
    Boolean(selected),
  );
  const detail = info.data;
  return (
    <>
      <div className="panel-heading between">
        <h2>Record results</h2>
        <div className="controls">
          <select
            aria-label="Result source"
            value={source}
            onChange={(event) => {
              setSource(
                event.target.value === "internal" ? "internal" : "bank",
              );
              setPage(1);
            }}
          >
            <option value="bank">Bank</option>
            <option value="internal">Internal</option>
          </select>
        </div>
      </div>
      <div className="px-5">
        <Feedback error={query.error} />
        {query.error && (
          <Button variant="outline" onClick={query.reload}>
            Retry
          </Button>
        )}
      </div>
      {query.loading && <Loading text="Loading results…" />}
      {query.data && (
        <>
          <RecordTable rows={query.data.items} onSelect={select} />
          <Pagination
            page={page}
            total={query.data.total}
            size={25}
            onChange={setPage}
          />
        </>
      )}
      {selected && (
        <Modal title="Record result" close={() => select("")}>
          <div className="stack">
            <Feedback error={info.error} />
            {info.error && (
              <Button variant="outline" onClick={info.reload}>
                Retry
              </Button>
            )}
            {info.loading && <Loading text="Loading result…" />}
            {detail && (
              <>
                <div className="row">
                  <strong>
                    {detail.record.reference ||
                      "Source row " + detail.record.row_number}
                  </strong>
                  <Badge state={detail.record.status} />
                </div>
                {detail.counterpart && (
                  <Comparison
                    record={detail.record}
                    other={detail.counterpart}
                    showIds
                  />
                )}
                {detail.candidates
                  .filter((item) => item.kind === "amount_mismatch")
                  .map((item) => (
                    <details key={item.id}>
                      <summary>
                        Amount mismatch ·{" "}
                        {money(
                          String(item.components.amount_difference),
                          detail.record.currency,
                        )}
                      </summary>
                      <Comparison
                        record={detail.record}
                        other={item.counterpart}
                        showIds
                      />
                    </details>
                  ))}
                <p className="small muted">
                  {detail.record.method && label(detail.record.method) + " · "}
                  {detail.filename} · Row {detail.record.row_number}
                  {detail.decided_at && " · " + stamp(detail.decided_at)}
                </p>
                {detail.decision_reason && (
                  <p>Reason: {detail.decision_reason}</p>
                )}
                {detail.record.exclusion && <p>{detail.record.exclusion}</p>}
              </>
            )}
          </div>
        </Modal>
      )}
    </>
  );
}

function Audit({ id, complete }: { id: string; complete: boolean }) {
  const [actor, setActor] = useState("");
  const [action, setAction] = useState("");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [page, setPage] = useState(1);
  const query = useQuery(
    useCallback(
      async (signal) =>
        read(
          await api.GET("/v1/runs/{run_id}/audit", {
            params: {
              path: { run_id: id },
              query: {
                actor: actor || undefined,
                action: action || undefined,
                from_date: from || undefined,
                to_date: to || undefined,
                page,
              },
            },
            signal,
          }),
        ),
      [id, actor, action, from, to, page],
    ),
  );
  const actions = [
    "run_created",
    "source_uploaded",
    "source_removed",
    "mapping_validated",
    "source_confirmed",
    "run_queued",
    "run_started",
    "run_completed",
    "run_interrupted",
    "run_recovered",
    "run_failed",
    "exact_match",
    "approve",
    "reject",
    "link",
    "undo",
    "raw_file_expired",
  ];
  return (
    <>
      <div className="panel-heading between">
        <div>
          <h2>Decision history</h2>
          <p>Events are shown in chronological order in UTC.</p>
        </div>
        {complete && (
          <Download
            id={id}
            format="csv"
            title="Export audit CSV"
            dataset="audit"
          />
        )}
      </div>
      <div className="panel-pad controls">
        <label>
          Actor
          <input
            type="search"
            value={actor}
            onChange={(event) => {
              setActor(event.target.value);
              setPage(1);
            }}
            placeholder="Email or System"
          />
        </label>
        <label>
          Action
          <select
            value={action}
            onChange={(event) => {
              setAction(event.target.value);
              setPage(1);
            }}
          >
            <option value="">All actions</option>
            {actions.map((item) => (
              <option value={item} key={item}>
                {label(item)}
              </option>
            ))}
          </select>
        </label>
        <label>
          From date
          <input
            type="date"
            value={from}
            onChange={(event) => {
              setFrom(event.target.value);
              setPage(1);
            }}
          />
        </label>
        <label>
          To date
          <input
            type="date"
            value={to}
            onChange={(event) => {
              setTo(event.target.value);
              setPage(1);
            }}
          />
        </label>
      </div>
      <div className="px-5">
        <Feedback error={query.error} />
        {query.error && (
          <Button variant="outline" onClick={query.reload}>
            Retry
          </Button>
        )}
      </div>
      {query.loading && <Loading text="Loading audit events…" />}
      {query.data?.items.length ? (
        <>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Time (UTC)</th>
                  <th>Actor</th>
                  <th>Action</th>
                  <th>Record or entity</th>
                  <th>Reason</th>
                  <th>Details</th>
                </tr>
              </thead>
              <tbody>
                {query.data.items.map((item) => (
                  <tr key={item.id}>
                    <td>{stamp(item.timestamp)}</td>
                    <td>{item.actor}</td>
                    <td>{label(item.action)}</td>
                    <td className="wrap mono">{item.entity_id ?? "—"}</td>
                    <td className="wrap">{item.reason ?? "—"}</td>
                    <td>
                      <details>
                        <summary>View change</summary>
                        <pre>
                          {JSON.stringify(
                            {
                              before: item.before,
                              after: item.after,
                              algorithm: item.algorithm,
                            },
                            null,
                            2,
                          )}
                        </pre>
                      </details>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <Pagination
            page={page}
            total={query.data.total}
            size={25}
            onChange={setPage}
          />
        </>
      ) : (
        !query.loading &&
        !query.error && <Empty title="No audit events match these filters" />
      )}
    </>
  );
}

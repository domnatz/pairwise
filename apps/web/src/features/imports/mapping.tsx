"use client";

import { useCallback, useState, type FormEvent } from "react";
import { api, message, read, type Schema } from "@/lib/api";
import { money } from "@/lib/format";
import { useQuery } from "@/lib/use-query";
import { Button } from "@/components/ui/button";
import { Feedback, Loading } from "@/components/ui/feedback";
import { Pagination } from "@/components/ui/pagination";

const fields = [
  ["date_column", "Date column"],
  ["amount_column", "Signed amount column"],
  ["debit_column", "Debit column"],
  ["credit_column", "Credit column"],
  ["reference_column", "Reference column"],
  ["description_column", "Description column"],
  ["currency_column", "Currency column"],
  ["direction_column", "Direction column"],
] as const;
const aliases: Record<string, string[]> = {
  date_column: ["date", "posting date", "transaction date"],
  amount_column: ["amount", "signed amount", "total"],
  reference_column: ["reference", "ref", "transaction id", "invoice"],
  description_column: ["description", "memo", "details"],
  currency_column: ["currency"],
};

export function MappingEditor({
  batch,
  onConfirm,
}: {
  batch: Schema["ImportView"];
  onConfirm: () => void;
}) {
  const [sheet, setSheet] = useState(
    String(batch.mapping?.sheet ?? batch.sheets[0] ?? ""),
  );
  const columns = useQuery(
    useCallback(
      async (signal) =>
        read(
          await api.GET("/v1/imports/{batch_id}/columns", {
            params: {
              path: { batch_id: batch.id },
              query: { sheet: sheet || undefined },
            },
            signal,
          }),
        ),
      [batch.id, sheet],
    ),
  );
  return (
    <div className="stack">
      {batch.sheets.length > 0 && (
        <label>
          Worksheet
          <select
            value={sheet}
            onChange={(event) => setSheet(event.target.value)}
          >
            {batch.sheets.map((name) => (
              <option key={name}>{name}</option>
            ))}
          </select>
        </label>
      )}
      {columns.error && (
        <div className="row">
          <Feedback error={columns.error} />
          <Button variant="outline" onClick={columns.reload}>
            Retry
          </Button>
        </div>
      )}
      {columns.loading && <Loading text="Reading source columns…" />}
      {columns.data && (
        <MappingForm
          key={sheet}
          headers={columns.data.headers}
          sheet={sheet}
          batch={batch}
          onConfirm={onConfirm}
        />
      )}
    </div>
  );
}

function MappingForm({
  headers,
  sheet,
  batch,
  onConfirm,
}: {
  headers: string[];
  sheet: string;
  batch: Schema["ImportView"];
  onConfirm: () => void;
}) {
  const saved = batch.mapping?.sheet === (sheet || null) ? batch.mapping : null;
  const [amountMode, setAmountMode] = useState(
    saved?.debit_column ? "split" : "signed",
  );
  const [preview, setPreview] = useState<Schema["Preview"] | null>(null);
  const [mapping, setMapping] = useState<Schema["Mapping"] | null>(null);
  const [exclude, setExclude] = useState(false);
  const [page, setPage] = useState(1);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const path = { batch_id: batch.id };

  function initial(key: string) {
    return String(
      saved?.[key] ??
        headers.find((name) => aliases[key]?.includes(name.toLowerCase())) ??
        "",
    );
  }

  async function validate(value: Schema["Mapping"], issuePage = 1) {
    setBusy(true);
    setError(null);
    try {
      const result = read(
        await api.PUT("/v1/imports/{batch_id}/mapping", {
          params: { path },
          body: { mapping: value, page: issuePage },
        }),
      );
      setPreview(result);
      setMapping(value);
      setPage(issuePage);
    } catch (cause) {
      setError(message(cause));
    } finally {
      setBusy(false);
    }
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const value = (name: string) => String(form.get(name) || "") || null;
    await validate({
      sheet: sheet || null,
      date_column: value("date_column") ?? "",
      date_format: (value("date_format") ??
        "%Y-%m-%d") as Schema["Mapping"]["date_format"],
      number_format: value("number_format") === "comma" ? "comma" : "dot",
      amount_column: value("amount_column"),
      debit_column: value("debit_column"),
      credit_column: value("credit_column"),
      reference_column: value("reference_column"),
      description_column: value("description_column"),
      currency_column: value("currency_column"),
      direction_column: value("direction_column"),
      positive_direction:
        value("positive_direction") === "outflow" ? "outflow" : "inflow",
      debit_direction:
        value("debit_direction") === "inflow" ? "inflow" : "outflow",
    });
  }

  async function confirm() {
    setBusy(true);
    setError(null);
    try {
      read(
        await api.POST("/v1/imports/{batch_id}/confirm", {
          params: { path },
          body: { exclude_invalid: exclude },
        }),
      );
      onConfirm();
    } catch (cause) {
      setError(message(cause));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <form
        className="stack"
        onSubmit={submit}
        onChange={() => {
          setPreview(null);
          setExclude(false);
        }}
      >
        <div className="mapping-grid">
          <label>
            Amount layout
            <select
              value={amountMode}
              onChange={(event) => setAmountMode(event.target.value)}
            >
              <option value="signed">Signed amount</option>
              <option value="split">Debit and credit</option>
            </select>
          </label>
          <label>
            Date format
            <select
              name="date_format"
              defaultValue={String(saved?.date_format ?? "%Y-%m-%d")}
            >
              <option value="%Y-%m-%d">YYYY-MM-DD</option>
              <option value="%m/%d/%Y">MM/DD/YYYY</option>
              <option value="%d/%m/%Y">DD/MM/YYYY</option>
              <option value="%d-%m-%Y">DD-MM-YYYY</option>
            </select>
          </label>
          <label>
            Number format
            <select
              name="number_format"
              defaultValue={String(saved?.number_format ?? "dot")}
            >
              <option value="dot">1,234.56</option>
              <option value="comma">1.234,56</option>
            </select>
          </label>
          {amountMode === "signed" ? (
            <label>
              Positive amounts mean
              <select
                name="positive_direction"
                defaultValue={String(saved?.positive_direction ?? "inflow")}
              >
                <option value="inflow">Inflow</option>
                <option value="outflow">Outflow</option>
              </select>
            </label>
          ) : (
            <label>
              Debit amounts mean
              <select
                name="debit_direction"
                defaultValue={String(saved?.debit_direction ?? "outflow")}
              >
                <option value="outflow">Outflow</option>
                <option value="inflow">Inflow</option>
              </select>
            </label>
          )}
          {fields
            .filter(([key]) =>
              amountMode === "signed"
                ? !["debit_column", "credit_column"].includes(key)
                : key !== "amount_column",
            )
            .map(([key, title]) => {
              const required = [
                "date_column",
                "amount_column",
                "debit_column",
                "credit_column",
              ].includes(key);
              return (
                <label key={key}>
                  {title}
                  {!required ? " (optional)" : ""}
                  <select
                    name={key}
                    defaultValue={initial(key)}
                    required={required}
                  >
                    <option value="">
                      {required ? "Choose column" : "No column"}
                    </option>
                    {headers.map((header) => (
                      <option key={header}>{header}</option>
                    ))}
                  </select>
                </label>
              );
            })}
        </div>
        <p className="muted small">
          Map at least one of reference or description. An explicit direction
          column must contain “inflow” or “outflow”.
        </p>
        <div className="actions">
          <Button type="submit" variant="outline" disabled={busy}>
            {busy ? "Working…" : "Validate and preview"}
          </Button>
        </div>
      </form>
      <Feedback error={error} />
      {preview && (
        <div className="stack">
          <div className="notice" role="status">
            {preview.valid} eligible · {preview.invalid} invalid ·{" "}
            {preview.outside_range} outside the date range. Inflows{" "}
            {money(preview.totals.inflow)} · Outflows{" "}
            {money(preview.totals.outflow)}.
          </div>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Source row</th>
                  <th>Original values</th>
                  <th>Normalized date</th>
                  <th>Amount</th>
                  <th>Direction</th>
                </tr>
              </thead>
              <tbody>
                {preview.rows.map((row) => (
                  <tr key={row.row_number}>
                    <td>{row.row_number}</td>
                    <td className="wrap">
                      {Object.values(row.raw)
                        .map((value) => String(value ?? ""))
                        .join(" · ")}
                    </td>
                    <td>{row.transaction_date ?? "—"}</td>
                    <td>{money(row.amount)}</td>
                    <td>{row.direction ?? "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {preview.invalid > 0 && (
            <>
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Source row</th>
                      <th>Validation error</th>
                    </tr>
                  </thead>
                  <tbody>
                    {preview.issues.map((row) => (
                      <tr key={row.row_number}>
                        <td>{row.row_number}</td>
                        <td>{row.exclusion}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <Pagination
                page={page}
                size={15}
                total={preview.invalid}
                onChange={(next) => {
                  if (mapping) void validate(mapping, next);
                }}
              />
              <label className="check">
                <input
                  checked={exclude}
                  type="checkbox"
                  onChange={(event) => setExclude(event.target.checked)}
                />
                Explicitly exclude the {preview.invalid} invalid row(s)
              </label>
            </>
          )}
          <div className="actions">
            <Button
              onClick={confirm}
              disabled={
                busy || preview.valid === 0 || (preview.invalid > 0 && !exclude)
              }
            >
              Confirm {batch.source === "bank" ? "bank" : "internal"} source
            </Button>
          </div>
        </div>
      )}
    </>
  );
}

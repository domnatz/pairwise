import { Badge, Empty } from "@/components/ui/feedback";
import { type Schema } from "@/lib/api";
import { exceptionLabels, label, money } from "@/lib/format";

export function RecordTable({
  rows,
  selected,
  showSource = false,
  onSelect,
}: {
  rows: Schema["RecordView"][];
  selected?: string;
  showSource?: boolean;
  onSelect?: (id: string) => void;
}) {
  if (!rows.length) return <Empty title="No records match these filters" />;
  return (
    <div className="table-wrap">
      <table className="record-table">
        <thead>
          <tr>
            <th>Row</th>
            {showSource && <th>Source</th>}
            <th>Record</th>
            <th>Date</th>
            <th className="right">Amount</th>
            <th>Status</th>
            <th>Score / method</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr
              key={row.id}
              className={row.id === selected ? "selected" : undefined}
            >
              <td className="muted mono">{row.row_number}</td>
              {showSource && <td>{label(row.source)}</td>}
              <td className="wrap">
                {onSelect ? (
                  <button
                    className="record-link"
                    onClick={() => onSelect(row.id)}
                    aria-pressed={selected === row.id}
                  >
                    {row.reference ||
                      row.description ||
                      "Source row " + row.row_number}
                  </button>
                ) : (
                  <strong>{row.reference || "—"}</strong>
                )}
                {row.description && (
                  <div className="small muted">{row.description}</div>
                )}
              </td>
              <td className="mono whitespace-nowrap">
                {row.transaction_date ?? "—"}
              </td>
              <td className="right mono whitespace-nowrap">
                {money(row.amount, row.currency)}
                {row.direction && (
                  <div className="small muted">{label(row.direction)}</div>
                )}
              </td>
              <td>
                <Badge state={row.status} />
                {row.status !== "matched" &&
                  row.flags.map((flag) => (
                    <div className="small muted" key={flag}>
                      {exceptionLabels[flag] ?? label(flag)}
                    </div>
                  ))}
              </td>
              <td className="mono">
                {row.method
                  ? label(row.method)
                  : row.best_score
                    ? (Number(row.best_score) * 100).toFixed(1)
                    : "—"}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

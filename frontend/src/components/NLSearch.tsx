import { useState } from "react";
import { askQuestion, QueryResponse, RateRow } from "../api";

function describeFilters(filters: Record<string, unknown>): string {
  const entries = Object.entries(filters).filter(([, v]) => v !== undefined && v !== null && v !== "");
  if (entries.length === 0) return "no filters";
  return entries.map(([k, v]) => `${k}: ${Array.isArray(v) ? v.join(", ") : v}`).join(" · ");
}

export default function NLSearch() {
  const [question, setQuestion] = useState("");
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState<QueryResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!question.trim()) return;
    setLoading(true);
    setError(null);
    try {
      const res = await askQuestion(question);
      setResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      setResult(null);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="card">
      <form className="search-row" onSubmit={handleSubmit}>
        <input
          type="text"
          placeholder="e.g. What's the average rate for 90837 across all tiers?"
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
        />
        <button type="submit" disabled={loading}>
          {loading ? "Asking…" : "Ask"}
        </button>
      </form>

      {error && <div className="error">{error}</div>}

      {result && (
        <>
          <div className="interpreted">
            Understood as:{" "}
            {result.type === "aggregate" ? result.metric : result.type === "sql" ? "custom SQL query" : "list rows"}
            {result.type === "aggregate" && result.group_by ? ` grouped by ${result.group_by}` : ""}
            {result.type !== "sql" && <> — {describeFilters(result.filters_used)}</>}
          </div>
          <div className="summary">{result.summary}</div>

          {result.type === "sql" && (
            <pre className="sql-block">{result.sql}</pre>
          )}

          {result.type === "aggregate" && result.group_by && (
            <div className="table-wrap" style={{ marginTop: 12 }}>
              <table>
                <thead>
                  <tr>
                    <th>{result.group_by}</th>
                    <th>{result.metric}</th>
                    <th>Contracts (n)</th>
                  </tr>
                </thead>
                <tbody>
                  {result.results.map((r) => (
                    <tr key={String(r.group)}>
                      <td>{r.group}</td>
                      <td>{r.value === null ? "n/a" : r.value.toFixed(2)}</td>
                      <td>{r.count}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {result.type === "aggregate" && result.supporting_rows.length > 0 && (
            <>
              <p className="supporting-label">Supporting row(s):</p>
              <RowsTable rows={result.supporting_rows} />
            </>
          )}

          {result.type === "rows" && result.rows.length > 0 && <RowsTable rows={result.rows.slice(0, 50)} />}

          {result.type === "sql" && result.rows.length > 0 && (
            <DynamicTable columns={result.columns} rows={result.rows} />
          )}
        </>
      )}
    </div>
  );
}

function DynamicTable({ columns, rows }: { columns: string[]; rows: Record<string, unknown>[] }) {
  return (
    <div className="table-wrap" style={{ marginTop: 12 }}>
      <table>
        <thead>
          <tr>
            {columns.map((c) => (
              <th key={c}>{c}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, i) => (
            <tr key={i}>
              {columns.map((c) => (
                <td key={c} title={String(row[c] ?? "")}>
                  {String(row[c] ?? "")}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function RowsTable({ rows }: { rows: RateRow[] }) {
  return (
    <div className="table-wrap" style={{ marginTop: 12 }}>
      <table>
        <thead>
          <tr>
            <th>Code</th>
            <th>Description</th>
            <th>Plan</th>
            <th>Rate</th>
            <th>Tier</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.id}>
              <td>{row.billing_code}</td>
              <td title={row.code_description ?? ""}>{row.code_description}</td>
              <td>{row.plan_name}</td>
              <td>${row.negotiated_rate.toFixed(2)}</td>
              <td>{row.rate_tier}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

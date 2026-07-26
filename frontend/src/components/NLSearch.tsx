import { useState } from "react";
import { askQuestion, RateRow } from "../api";

export default function NLSearch() {
  const [question, setQuestion] = useState("");
  const [loading, setLoading] = useState(false);
  const [summary, setSummary] = useState<string | null>(null);
  const [rows, setRows] = useState<RateRow[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!question.trim()) return;
    setLoading(true);
    setError(null);
    try {
      const res = await askQuestion(question);
      setSummary(res.summary);
      setRows(res.rows);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      setSummary(null);
      setRows(null);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="card">
      <form className="search-row" onSubmit={handleSubmit}>
        <input
          type="text"
          placeholder="e.g. What's the highest rate for 90837 for Blue Essentials?"
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
        />
        <button type="submit" disabled={loading}>
          {loading ? "Asking…" : "Ask"}
        </button>
      </form>

      {error && <div className="error">{error}</div>}
      {summary && <div className="summary">{summary}</div>}

      {rows && rows.length > 0 && (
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
              {rows.slice(0, 50).map((row) => (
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
      )}
    </div>
  );
}

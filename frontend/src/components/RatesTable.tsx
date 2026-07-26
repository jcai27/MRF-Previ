import { useEffect, useState } from "react";
import { fetchRates, fetchMeta, RateRow, MetaResponse } from "../api";

const COLUMNS: { key: keyof RateRow; label: string; sortable?: boolean }[] = [
  { key: "billing_code", label: "Code", sortable: true },
  { key: "code_description", label: "Description" },
  { key: "plan_name", label: "Plan", sortable: true },
  { key: "negotiated_rate", label: "Rate", sortable: true },
  { key: "rate_tier", label: "Tier", sortable: true },
  { key: "billing_class", label: "Class" },
  { key: "npi_count", label: "# Providers" },
  { key: "tins", label: "TIN(s)" },
];

const PAGE_SIZE = 25;

export default function RatesTable() {
  const [meta, setMeta] = useState<MetaResponse | null>(null);
  const [billingCode, setBillingCode] = useState("");
  const [planName, setPlanName] = useState("");
  const [rateTier, setRateTier] = useState("");
  const [sort, setSort] = useState("negotiated_rate");
  const [sortDir, setSortDir] = useState<"asc" | "desc">("desc");
  const [page, setPage] = useState(0);
  const [rows, setRows] = useState<RateRow[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    fetchMeta().then(setMeta).catch(() => {});
  }, []);

  useEffect(() => {
    setLoading(true);
    fetchRates({
      billing_code: billingCode || undefined,
      plan_name: planName || undefined,
      rate_tier: rateTier || undefined,
      sort,
      sort_dir: sortDir,
      limit: PAGE_SIZE,
      offset: page * PAGE_SIZE,
    })
      .then((res) => {
        setRows(res.rows);
        setTotal(res.total);
      })
      .finally(() => setLoading(false));
  }, [billingCode, planName, rateTier, sort, sortDir, page]);

  function toggleSort(key: string) {
    if (sort === key) {
      setSortDir(sortDir === "asc" ? "desc" : "asc");
    } else {
      setSort(key);
      setSortDir("desc");
    }
    setPage(0);
  }

  const maxPage = Math.max(0, Math.ceil(total / PAGE_SIZE) - 1);

  return (
    <div className="card">
      <div className="filters">
        <select
          value={billingCode}
          onChange={(e) => {
            setBillingCode(e.target.value);
            setPage(0);
          }}
        >
          <option value="">All codes</option>
          {meta?.billing_codes.map((c) => (
            <option key={c} value={c}>
              {c}
            </option>
          ))}
        </select>
        <select
          value={planName}
          onChange={(e) => {
            setPlanName(e.target.value);
            setPage(0);
          }}
        >
          <option value="">All plans</option>
          {meta?.plan_names.map((p) => (
            <option key={p} value={p}>
              {p}
            </option>
          ))}
        </select>
        <select
          value={rateTier}
          onChange={(e) => {
            setRateTier(e.target.value);
            setPage(0);
          }}
        >
          <option value="">All tiers</option>
          {meta?.rate_tiers.map((t) => (
            <option key={t} value={t}>
              {t}
            </option>
          ))}
        </select>
      </div>

      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              {COLUMNS.map((col) => (
                <th
                  key={col.key}
                  onClick={() => col.sortable && toggleSort(col.key)}
                >
                  {col.label}
                  {col.sortable && sort === col.key ? (sortDir === "asc" ? " ▲" : " ▼") : ""}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.id}>
                {COLUMNS.map((col) => (
                  <td key={col.key} title={String(row[col.key] ?? "")}>
                    {col.key === "negotiated_rate"
                      ? `$${row.negotiated_rate.toFixed(2)}`
                      : String(row[col.key] ?? "")}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="pagination">
        <span>
          {loading ? "Loading…" : `${total.toLocaleString()} rows total — page ${page + 1} of ${maxPage + 1}`}
        </span>
        <div>
          <button disabled={page === 0} onClick={() => setPage((p) => p - 1)}>
            Prev
          </button>{" "}
          <button disabled={page >= maxPage} onClick={() => setPage((p) => p + 1)}>
            Next
          </button>
        </div>
      </div>
    </div>
  );
}

const BASE_URL = "http://127.0.0.1:8000";

export interface RateRow {
  id: number;
  source_file: string;
  plan_name: string;
  billing_code: string;
  billing_code_type: string | null;
  code_description: string | null;
  negotiated_rate: number;
  negotiated_type: string | null;
  billing_class: string | null;
  service_code: string | null;
  provider_group_ids: string | null;
  npi_count: number | null;
  tins: string | null;
  rate_tier: string | null;
}

export interface RatesResponse {
  total: number;
  rows: RateRow[];
}

export interface MetaResponse {
  billing_codes: string[];
  plan_names: string[];
  rate_tiers: string[];
}

export interface AggregateResult {
  group: string | number | null;
  value: number | null;
  count: number;
}

export interface RowsQueryResponse extends RatesResponse {
  type: "rows";
  filters_used: Record<string, unknown>;
  summary: string;
}

export interface AggregateQueryResponse {
  type: "aggregate";
  filters_used: Record<string, unknown>;
  summary: string;
  metric: string;
  group_by: string | null;
  results: AggregateResult[];
  supporting_rows: RateRow[];
}

export interface SqlQueryResponse {
  type: "sql";
  sql: string;
  filters_used: Record<string, unknown>;
  summary: string;
  columns: string[];
  rows: Record<string, unknown>[];
  total_returned: number;
}

export type QueryResponse = RowsQueryResponse | AggregateQueryResponse | SqlQueryResponse;

export interface RatesFilters {
  billing_code?: string;
  plan_name?: string;
  rate_tier?: string;
  min_rate?: number;
  max_rate?: number;
  sort?: string;
  sort_dir?: "asc" | "desc";
  limit?: number;
  offset?: number;
}

export async function fetchRates(filters: RatesFilters): Promise<RatesResponse> {
  const params = new URLSearchParams();
  Object.entries(filters).forEach(([key, value]) => {
    if (value !== undefined && value !== "") params.set(key, String(value));
  });
  const res = await fetch(`${BASE_URL}/api/rates?${params.toString()}`);
  if (!res.ok) throw new Error(`Failed to fetch rates (${res.status})`);
  return res.json();
}

export async function fetchMeta(): Promise<MetaResponse> {
  const res = await fetch(`${BASE_URL}/api/meta`);
  if (!res.ok) throw new Error(`Failed to fetch meta (${res.status})`);
  return res.json();
}

export async function askQuestion(question: string): Promise<QueryResponse> {
  const res = await fetch(`${BASE_URL}/api/query`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question }),
  });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail || `Query failed (${res.status})`);
  }
  return res.json();
}

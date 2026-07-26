"""Stream-parse a CMS in-network-rates MRF file and store rows for TARGET_CODES.

Usage: python -m ingest.ingest <url> [--limit N]

Single pass over the gzip stream: provider_references (which precedes
in_network in this schema) is used to build a group_id -> {npi_count, tins}
lookup, then in_network items are inspected one at a time. For items whose
billing_code is not in TARGET_CODES, the (often large) negotiated_rates
array is skipped by tracking nesting depth rather than being parsed into
Python objects, which is what keeps this tractable on multi-GB files.
"""
import argparse
import gzip
import re
import sys
import time

import ijson
import requests

from ingest.codes import TARGET_CODES
from app.db import get_conn, init_db

CHUNK_SIZE = 1024 * 1024


class ProgressReader:
    """Wraps a file-like object, printing periodic download progress."""

    def __init__(self, fileobj, total_size=None, label="download"):
        self._f = fileobj
        self._total = total_size
        self._label = label
        self._read = 0
        self._last_print = 0.0

    def read(self, n=-1):
        chunk = self._f.read(n)
        self._read += len(chunk)
        now = time.time()
        if now - self._last_print > 5:
            self._last_print = now
            if self._total:
                pct = 100 * self._read / self._total
                print(f"[{self._label}] {self._read/1e6:,.0f}MB / {self._total/1e6:,.0f}MB ({pct:.1f}%)", file=sys.stderr)
            else:
                print(f"[{self._label}] {self._read/1e6:,.0f}MB read", file=sys.stderr)
        return chunk


def plan_name_from_url(url: str) -> str:
    fname = url.split("?")[0].rstrip("/").split("/")[-1]
    fname = re.sub(r"\.json\.gz$", "", fname)
    m = re.match(r"^\d{4}-\d{2}-\d{2}_(.*?)_in-network-rates", fname)
    middle = m.group(1) if m else fname
    middle = re.sub(r"^Blue-Cross-and-Blue-Shield-of-Texas_?", "", middle)
    return middle.replace("-", " ").replace("_", " ").strip() or fname


def flatten_rows(item_scalars, negotiated_rates, provider_lookup):
    rows = []
    billing_code = item_scalars.get("billing_code")
    billing_code_type = item_scalars.get("billing_code_type")
    description = item_scalars.get("description") or item_scalars.get("name")

    for nr in negotiated_rates:
        group_ids = nr.get("provider_references") or []
        npi_count = 0
        tins = set()
        for gid in group_ids:
            info = provider_lookup.get(gid)
            if info:
                npi_count += info["npi_count"]
                tins |= info["tins"]
        for grp in nr.get("provider_groups", []) or []:
            npi_count += len(grp.get("npi") or [])
            tin = grp.get("tin") or {}
            if tin.get("value"):
                tins.add(str(tin["value"]))

        for price in nr.get("negotiated_prices", []) or []:
            rate = price.get("negotiated_rate")
            rows.append({
                "billing_code": billing_code,
                "billing_code_type": billing_code_type,
                "code_description": description,
                "negotiated_rate": float(rate) if rate is not None else None,
                "negotiated_type": price.get("negotiated_type"),
                "billing_class": price.get("billing_class"),
                "service_code": ",".join(price.get("service_code") or []),
                "provider_group_ids": ",".join(str(g) for g in group_ids),
                "npi_count": npi_count or None,
                "tins": ",".join(sorted(tins)) if tins else None,
            })
    return rows


def parse_stream(fileobj):
    """Single-pass parse. Returns (rows, stats dict)."""
    provider_lookup = {}
    rows = []

    pr_builder = None

    item_scalars = None
    item_billing_code = None
    nr_builder = None
    in_negotiated_rates = False
    skip_depth = 0

    total_items = 0
    matched_items = 0
    total_provider_groups = 0

    for prefix, event, value in ijson.parse(fileobj):
        # ---- provider_references section ----
        if prefix == "provider_references.item" and event == "start_map":
            pr_builder = ijson.ObjectBuilder()
        if pr_builder is not None:
            pr_builder.event(event, value)
            if prefix == "provider_references.item" and event == "end_map":
                pr = pr_builder.value
                pr_builder = None
                total_provider_groups += 1
                group_id = pr.get("provider_group_id")
                npi_count = 0
                tins = set()
                for grp in pr.get("provider_groups", []) or []:
                    npi_count += len(grp.get("npi") or [])
                    tin = grp.get("tin") or {}
                    if tin.get("value"):
                        tins.add(str(tin["value"]))
                if group_id is not None:
                    provider_lookup[group_id] = {"npi_count": npi_count, "tins": tins}
            continue

        # ---- in_network section ----
        if prefix == "in_network.item" and event == "start_map":
            item_scalars = {}
            item_billing_code = None
            total_items += 1

        if item_scalars is None:
            continue

        if prefix == "in_network.item.billing_code":
            item_billing_code = value
            item_scalars["billing_code"] = value
        elif prefix == "in_network.item.billing_code_type":
            item_scalars["billing_code_type"] = value
        elif prefix == "in_network.item.description":
            item_scalars["description"] = value
        elif prefix == "in_network.item.name":
            item_scalars["name"] = value

        if prefix == "in_network.item.negotiated_rates" and event == "start_array":
            if item_billing_code in TARGET_CODES:
                nr_builder = ijson.ObjectBuilder()
                nr_builder.event(event, value)
            else:
                skip_depth = 1
            in_negotiated_rates = True
            continue

        if in_negotiated_rates:
            if nr_builder is not None:
                nr_builder.event(event, value)
                if prefix == "in_network.item.negotiated_rates" and event == "end_array":
                    negotiated_rates = nr_builder.value
                    nr_builder = None
                    in_negotiated_rates = False
                    rows.extend(flatten_rows(item_scalars, negotiated_rates, provider_lookup))
                    matched_items += 1
            else:
                if event in ("start_array", "start_map"):
                    skip_depth += 1
                elif event in ("end_array", "end_map"):
                    skip_depth -= 1
                    if skip_depth == 0:
                        in_negotiated_rates = False
            continue

        if prefix == "in_network.item" and event == "end_map":
            item_scalars = None
            item_billing_code = None

    stats = {
        "total_in_network_items": total_items,
        "matched_in_network_items": matched_items,
        "provider_groups_seen": total_provider_groups,
        "rows_extracted": len(rows),
    }
    return rows, stats


def ingest(url: str) -> None:
    init_db()
    plan_name = plan_name_from_url(url)
    source_file = url.split("?")[0].split("/")[-1]

    print(f"Fetching {source_file} (plan: {plan_name})", file=sys.stderr)
    resp = requests.get(url, stream=True, timeout=120)
    resp.raise_for_status()
    total_size = int(resp.headers.get("content-length", 0)) or None

    raw = ProgressReader(resp.raw, total_size=total_size, label=source_file)
    gz = gzip.GzipFile(fileobj=raw)

    rows, stats = parse_stream(gz)
    print(f"Parse stats: {stats}", file=sys.stderr)

    conn = get_conn()
    try:
        conn.executemany(
            """
            INSERT INTO rates (
                source_file, plan_name, billing_code, billing_code_type,
                code_description, negotiated_rate, negotiated_type, billing_class,
                service_code, provider_group_ids, npi_count, tins
            ) VALUES (:source_file, :plan_name, :billing_code, :billing_code_type,
                      :code_description, :negotiated_rate, :negotiated_type, :billing_class,
                      :service_code, :provider_group_ids, :npi_count, :tins)
            """,
            [{**r, "source_file": source_file, "plan_name": plan_name} for r in rows],
        )
        conn.commit()
    finally:
        conn.close()
    print(f"Inserted {len(rows)} rows into rates.db", file=sys.stderr)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("url")
    args = parser.parse_args()
    ingest(args.url)


if __name__ == "__main__":
    main()

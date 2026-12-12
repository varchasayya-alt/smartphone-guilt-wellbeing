"""Rebuild the matched DISCONNECT file locally from just the two study inputs.

This optional reproduction helper was added for version 3. The original audit
and crosswalk scripts are in work/. Only the original audit writes an ID CSV.
Usage: python rebuild_linkage.py PATH_TO_GUILT_CSV PATH_TO_PRESSURE_PARQUET
"""
from collections import Counter
import argparse
import csv
import hashlib
from pathlib import Path

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.csv as pacsv
import pyarrow.parquet as pq


INPUT_SHA256 = (
    "d30d35fba588f06b13c2f3428921f51a4cf81d1761b36026223ebc1fe8ef805a",
    "d318d9d11f0e46c741a181b3dc5fdf3435e1c7872ed5e88e687d7738cb395cab",
)
TIMES = ("timeStampSent", "timeStampStart", "timeStampStop", "timeStampScheduled")


def index_surveys(table, csv_seconds):
    columns = []
    for field in TIMES:
        column = table[field]
        if column.null_count:
            raise ValueError("Incomplete survey timestamps")
        if csv_seconds:
            instant = pc.multiply_checked(pc.cast(column, pa.int64()), 1_000_000_000)
        else:
            instant = pc.cast(pc.cast(column, pa.timestamp("ns")), pa.int64())
        columns.append(instant.to_pylist())
    keys = list(zip(*columns))
    index = {key: row for row, key in enumerate(keys)}
    if len(index) != len(keys) or len(Counter(k[:3] for k in keys)) != len(keys):
        raise ValueError("Survey times do not identify unique records")
    return index


def rebuild(guilt, pressure):
    for source, expected in zip((guilt, pressure), INPUT_SHA256):
        if hashlib.sha256(source.read_bytes()).hexdigest() != expected:
            raise ValueError(f"Unrecognized input version: {source.name}. Check the source links and file versions.")
    with guilt.open(encoding="utf-8-sig", newline="") as stream:
        header = next(csv.reader(stream))
    options = pacsv.ConvertOptions(column_types={c: pa.string() for c in header},
                                   strings_can_be_null=False)
    g = pacsv.read_csv(guilt, convert_options=options)
    p = pq.read_table(pressure)
    gi, pi = index_surveys(g, True), index_surveys(p, False)
    if len(pi) != 42781 or not pi.keys() <= gi.keys():
        raise ValueError("The pressure records did not all match")
    # Three timestamps are unique. Sorting all four gives the original row order.
    common = sorted(pi)
    gr, pr = [gi[k] for k in common], [pi[k] for k in common]
    g = g.take(pa.array(gr, type=pa.int64()))
    p = p.take(pa.array(pr, type=pa.int64()))
    pairs = set(zip(g["ppcode"].to_pylist(), p["uuid"].to_pylist()))
    if len(pairs) != 774 or any(len({pair[i] for pair in pairs}) != 774 for i in (0, 1)):
        raise ValueError("Expected a one-to-one mapping for 774 participants")
    columns = [pa.array([i + 1 for i in ids], type=pa.int64()) for ids in (gr, pr)]
    names = ["link_guilt_record_1based", "link_pressure_record_1based"]
    for prefix, table in (("guilt_release__", g), ("pressure_release__", p)):
        columns.extend(table.columns)
        names.extend(prefix + name for name in table.column_names)
    merged = pa.Table.from_arrays(columns, names=names)
    destination = Path("outputs/DISCONNECT_linked_42781_beeps.parquet")
    destination.parent.mkdir(exist_ok=True)
    Path("work").mkdir(exist_ok=True)
    with destination.open("xb") as stream:
        pq.write_table(merged, stream, compression="zstd")
    print(f"Matched {len(pairs)} participants and {len(common)} surveys. Keep {destination} private.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("guilt_csv", type=Path)
    parser.add_argument("pressure_parquet", type=Path)
    args = parser.parse_args()
    rebuild(args.guilt_csv, args.pressure_parquet)

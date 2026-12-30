"""Score every header and line-item cell, including omitted and extra rows."""
import argparse
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path

from .compare import CELLS, FIELDS, NUMERIC
from .run import batch, inputs

COUNTS = ("fields", "correct_approved", "wrong_approved", "review_correct", "review_wrong",
          "missing_rows", "text_alone", "image_alone")
ABSENT = object()


def equal(key, actual, expected):
    if expected is ABSENT:
        return False
    if actual is None or expected is None:
        return actual is expected
    if key in NUMERIC:
        try:
            return Decimal(str(actual)) == Decimal(str(expected))
        except InvalidOperation:
            return False
    return actual == expected


def score(record, truth):
    counts = dict.fromkeys(COUNTS, 0)
    counts["id"] = record["id"]
    if "error" in record:
        counts["error"] = record["error"]

    def count(key, field, expected):
        counts["fields"] += 1
        correct = equal(key, field.get("value"), expected)
        if field.get("status") == "approved":
            counts["correct_approved" if correct else "wrong_approved"] += 1
        else:
            counts["review_correct" if correct else "review_wrong"] += 1
        for source in ("text", "image"):
            reading = field.get("readings", {}).get(source) or {}
            counts[source + "_alone"] += int(equal(key, reading.get("value"), expected))

    for key in FIELDS:
        count(key, record.get("fields", {}).get(key, {}), truth[key])
    actual, expected = record.get("line_items", []), truth["line_items"]
    # Missing rows contribute cells to the denominator but have no review controls.
    counts["missing_rows"] = max(0, len(expected) - len(actual)) * len(CELLS)
    counts["fields"] += counts["missing_rows"]
    for i, row in enumerate(actual):
        for key in CELLS:
            count(key, row.get(key, {}), expected[i][key] if i < len(expected) else ABSENT)
    counts["review"] = counts["review_correct"] + counts["review_wrong"]
    return counts


def measure(source, records=None, jobs=None):
    paths = inputs(source)
    if not paths:
        raise ValueError("No documents to measure.")
    if records is None:
        records = batch(source, jobs=jobs)
    rows = []
    for path, record in zip(paths, records, strict=True):
        answer = path.with_suffix(".truth.json")
        truth = json.loads(answer.read_text(encoding="utf-8-sig"))
        rows.append(score(record, truth))
    totals = {k: sum(r[k] for r in rows) for k in (*COUNTS, "review")}
    return dict(name=Path(source).name, documents=rows, totals=totals)


def table(result):
    rows = [("document", *COUNTS)]
    for row in result["documents"] + [dict(id="TOTAL", **result["totals"])]:
        rows.append((row["id"], *(str(row[k]) for k in COUNTS)))
    widths = [max(map(len, col)) for col in zip(*rows)]
    lines = [row[0].ljust(widths[0]) + "  " + "  ".join(s.rjust(w) for s, w in zip(row[1:], widths[1:]))
             for row in rows]
    lines += [f"{r['id']}: {r['error']}" for r in result["documents"] if "error" in r]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--jobs", type=int)
    parser.add_argument("--json", action="store_true", help="Write machine-readable counts to stdout.")
    args = parser.parse_args()
    result = measure(args.source, jobs=args.jobs)
    print(json.dumps(result, indent=2) if args.json else table(result))


if __name__ == "__main__":
    main()

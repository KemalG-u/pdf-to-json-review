"""Records the reader's output for the review page: site/data/*.json, page images and results.json."""
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from shutil import copy

SETS = [("reference", "14 reference files"), ("holdout", "6 files the reader never saw")]
OUT = Path("site/data")


def module(*args):
    return subprocess.run([sys.executable, "-m", *args], check=True, capture_output=True, text=True, encoding="utf-8").stdout


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    documents, results = [], []
    for folder, name in SETS:
        with tempfile.TemporaryDirectory() as tmp:
            module("reader.run", f"samples/{folder}", "--out", tmp)
            for entry in json.loads((Path(tmp) / "index.json").read_text(encoding="utf-8"))["documents"]:
                documents.append({**entry, "set": folder})
            for path in Path(tmp).iterdir():
                if path.name != "index.json":
                    copy(path, OUT / path.name)
        measured = json.loads(module("reader.measure", f"samples/{folder}", "--json"))
        total = measured.get("total") or measured["totals"]
        results.append({
            "name": name, "fields": total["fields"], "correct_approved": total["correct_approved"], "wrong_approved": total["wrong_approved"],
            "review": total["review_correct"] + total["review_wrong"],
            "text_alone": f"{total['text_alone']} correct", "image_alone": f"{total['image_alone']} correct",
        })
    for file, data in (("index.json", {"documents": documents}), ("results.json", results)):
        (OUT / file).write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(results, indent=1))


if __name__ == "__main__":
    main()

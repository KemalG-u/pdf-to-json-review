"""Record a directory of invoices. Use one process per active PDFium document."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone
from functools import lru_cache
from importlib.metadata import version
import json
import os
from pathlib import Path
import subprocess

from PIL import Image

from . import page_image, text_layer
from .compare import compare


@lru_cache(maxsize=1)
def versions():
    tools = {name: version(name) for name in ("pdfplumber", "pypdfium2", "Pillow")}
    output = subprocess.check_output([page_image.executable(), "--version"], timeout=10)
    tools["tesseract"] = output.decode("utf-8", "replace").splitlines()[0].strip()
    return tools


def process(path, out=None, identifier=None):
    path = Path(path)
    identifier = identifier or path.stem
    pages = []
    record = dict(id=identifier, pages=pages, recorded_at=datetime.now(timezone.utc).isoformat())

    def preview(i, image):
        width = min(1240, image.width)
        height = round(image.height * width / image.width)
        name = f"{identifier}-p{i+1}.webp"
        if out is not None:
            thumb = image.resize((width, height), Image.Resampling.LANCZOS)
            thumb.save(Path(out) / name, format="WEBP", quality=88, method=4)
        pages.append(dict(image=name, width=width, height=height))

    try:
        with path.open("rb") as stream:
            if b"%PDF-" not in stream.read(1024):
                raise ValueError("Empty file or invalid PDF header.")
        record["tools"] = versions()
        image = page_image.read(path, preview)
        text = text_layer.read(path)
        if not text and not image:
            raise ValueError("Empty PDF or no readable invoice fields.")
        record.update(compare(text, image))
    except Exception as exc:
        # Limit failures to the affected input. Never convert an error to approval.
        record["error"] = f"{type(exc).__name__}: {exc}"
    return record


def inputs(source):
    source = Path(source)
    if source.is_file():
        return [source]
    # JSON files in a document folder are metadata, never input documents.
    return sorted(p for p in source.iterdir() if p.is_file() and not p.name.startswith(".")
                  and p.suffix.lower() != ".json")


def _write(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def batch(source, out=None, jobs=None):
    paths = inputs(source)
    if out is not None:
        out = Path(out)
        out.mkdir(exist_ok=True, parents=True)
    names, used = [], {"index", "results"}
    for path in paths:
        name = path.stem
        n = 1
        while name.casefold() in used:
            n += 1
            name = f"{path.stem}-{n}"
        used.add(name.casefold())
        names.append(name)
    records = []
    if paths:
        workers = min(len(paths), jobs or min(6, os.cpu_count() or 1))
        with ProcessPoolExecutor(max_workers=workers) as pool:
            futures = [pool.submit(process, p, out, name) for p, name in zip(paths, names)]
            for name, future in zip(names, futures):
                try:
                    record = future.result()
                except Exception as exc:
                    record = dict(id=name, error=f"{type(exc).__name__}: {exc}")
                records.append(record)
                if out is not None:
                    _write(out / f"{name}.json", record)
    if out is not None:
        docs = [{key: r[key] for key in ("id", "error") if key in r} for r in records]
        _write(out / "index.json", dict(documents=docs))
    return records


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--jobs", type=int)
    args = parser.parse_args()
    for record in batch(args.source, args.out, args.jobs):
        print(record["id"], record.get("error", "OK"))


if __name__ == "__main__":
    main()

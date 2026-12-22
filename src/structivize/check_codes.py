"""Check a table of codes with the strict checks of the renderers and count their elements, without rendering.

For every distinct code, `verify_code()` of its renderer says whether the code is valid in its language and can be drawn
faithfully, and `statistics()` gives the element counts of the diagram (atoms, gates, classes, tasks, ...). This is much
faster than rendering and is used to filter a pool of generated codes before samples are selected and rendered.

Input:  parquet or jsonl with the columns
          renderer  name of a registered renderer, e.g. `circuit_spice`
          code      the code to check
          category  optional, passed to the renderer
          group     optional label that names the output file and is copied to the output, e.g. `<category>_<language>`
                    (default: the renderer name)
Output: <output-dir>/<group>.parquet with one row per distinct code:
          group, code_md5 (MD5 of the code as UTF-8), valid, error (message of the check, for invalid codes),
          stats (JSON {"<element type>": count}), details (JSON of further statistics, or "")

    python -m structivize.check_codes --input codes.parquet --output-dir checks --workers 12
"""

import argparse
import contextlib
import hashlib
import io
import json
import multiprocessing
import os
import tempfile

_STATE = {}
CHUNK = 200


def _init():
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        import structivize.renderers  # noqa: F401  registers all renderers
        from structivize.renderer import Renderer
    _STATE.update(Renderer=Renderer, work_dir=tempfile.mkdtemp(prefix="check_codes_"))


def check_code(renderer_name: str, code: str, category: str = "") -> dict:
    """{"valid", "error", "stats", "details"} for one code."""
    result = {"valid": False, "error": "", "stats": {}, "details": None}
    log = io.StringIO()
    try:
        with contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
            renderer = _STATE["Renderer"].registry[renderer_name](
                code=code, output_base_path=os.path.join(_STATE["work_dir"], "x"), category=category
            )
            renderer._current_tool = renderer.tools[0]
            result["valid"] = bool(renderer.verify_code())
            if result["valid"]:
                statistics = renderer.statistics()
                result["stats"] = {item.type: item.count for item in statistics.node_types}
                result["details"] = statistics.details
            else:
                result["error"] = log.getvalue().strip()[-300:]
    except Exception as error:  # noqa: BLE001  a single bad code must not stop the run
        result["error"] = f"{type(error).__name__}: {error}"[:300]
    return result


def _check_chunk(chunk: list) -> list:
    records = []
    for group, renderer_name, category, code in chunk:
        result = check_code(renderer_name, code, category)
        records.append(
            {
                "group": group,
                "code_md5": hashlib.md5(code.encode("utf-8")).hexdigest(),
                "valid": result["valid"],
                "error": result["error"],
                "stats": json.dumps(result["stats"]),
                "details": json.dumps(result["details"]) if result["details"] else "",
            }
        )
    return records


def _load_rows(path: str):
    import pandas as pd

    frame = pd.read_parquet(path) if path.endswith(".parquet") else pd.read_json(path, lines=True)
    if "category" not in frame.columns:
        frame["category"] = ""
    if "group" not in frame.columns:
        frame["group"] = frame["renderer"]
    return frame[["group", "renderer", "category", "code"]].drop_duplicates(["group", "code"])


def main():
    import pandas as pd

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--input", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--groups", nargs="*", default=None, help="only these groups (default: all)")
    parser.add_argument("--workers", type=int, default=max(1, multiprocessing.cpu_count() - 2))
    parser.add_argument("--limit", type=int, default=0, help="codes per group, for a quick look")
    args = parser.parse_args()

    os.makedirs(args.output_dir, exist_ok=True)
    rows = _load_rows(args.input)
    owner = os.environ.get("HOST_UID")
    for group, part in rows.groupby("group", sort=True):
        if args.groups and group not in args.groups:
            continue
        items = list(part.itertuples(index=False, name=None))
        if args.limit:
            items = items[: args.limit]
        chunks = [items[start : start + CHUNK] for start in range(0, len(items), CHUNK)]
        with multiprocessing.Pool(args.workers, initializer=_init) as pool:
            records = [record for chunk in pool.imap(_check_chunk, chunks) for record in chunk]
        table = pd.DataFrame(records, columns=["group", "code_md5", "valid", "error", "stats", "details"])
        path = os.path.join(args.output_dir, f"{group}.parquet")
        table.to_parquet(path, index=False)
        if owner:  # running as root in a container: hand the file back to the host user
            os.system(f"chown {owner}:{os.environ.get('HOST_GID', owner)} {path}")
        print(f"{group}: {len(table)} codes, {int(table.valid.sum())} valid, {int((~table.valid).sum())} invalid", flush=True)
        for message, count in table[~table.valid].error.str.slice(0, 70).value_counts().head(6).items():
            print(f"     {count:6d}  {message!r}", flush=True)


if __name__ == "__main__":
    main()

"""Render a table of codes to images, each with a tool setting drawn from `tool_settings.json` (resumable).

Input:  parquet or jsonl with the columns
          uid       unique key of the row; names the image and seeds the choice of the setting
          renderer  name of a registered renderer, e.g. `kg_xml`
          code      the code to render
          category  optional, passed to the renderer
Output: <output-dir>/images/<renderer>/<uid[:2]>/<uid>.png
        <output-dir>/render_meta.jsonl   one line per row: success, tool, tier, setting index, image size, statistics

A second run with the same output directory only renders the rows that have no line in `render_meta.jsonl` yet.

    python -m structivize.render_dataset --input rows.parquet --output-dir out --workers 12
"""

import argparse
import contextlib
import glob
import io
import json
import multiprocessing
import os
import shutil
import signal
import time

from structivize.tool_settings import load_tool_settings, select_tool_setting

_STATE = {}


def _init(output_dir: str, settings_path: str, seed: str, themed: bool, timeout: int):
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        import structivize.renderers  # noqa: F401  registers all renderers
        from structivize.renderer import Renderer
    _STATE.update(
        Renderer=Renderer, output_dir=output_dir, settings=load_tool_settings(settings_path), seed=seed, themed=themed, timeout=timeout
    )


def _on_timeout(signum, frame):
    raise TimeoutError("render timeout")


def _render(row: dict) -> dict:
    uid, renderer_name = str(row["uid"]), row["renderer"]
    work_base = os.path.join(_STATE["output_dir"], "work", renderer_name, uid)
    image_dir = os.path.join(_STATE["output_dir"], "images", renderer_name, uid[:2])
    os.makedirs(os.path.dirname(work_base), exist_ok=True)
    os.makedirs(image_dir, exist_ok=True)
    meta = {"uid": uid, "renderer": renderer_name, "success": False, "tool": "", "tier": "", "setting": -1, "image": ""}
    started = time.time()
    signal.signal(signal.SIGALRM, _on_timeout)
    signal.alarm(_STATE["timeout"])
    try:
        selection = select_tool_setting(renderer_name, uid, settings=_STATE["settings"], seed=_STATE["seed"]) if _STATE["themed"] else None
        kwargs = {"tool_configs": selection["tool_configs"]} if selection else {}
        renderer = _STATE["Renderer"].from_dict(
            renderer=renderer_name, code=row["code"], output_base_path=work_base, category=row.get("category") or "", **kwargs
        )
        result = renderer.render(tool=selection["tool"]) if selection else renderer.render()
        meta.update(tool=result.tool or "", tier=selection["tier"] if selection else "default", setting=selection["index"] if selection else -1)
        if result.success and result.path_image and os.path.isfile(result.path_image):
            target = os.path.join(image_dir, f"{uid}.png")
            shutil.move(result.path_image, target)
            meta.update(
                success=True,
                image=os.path.relpath(target, _STATE["output_dir"]),
                width=result.size.width if result.size else 0,
                height=result.size.height if result.size else 0,
                statistics={item.type: item.count for item in result.statistics.node_types} if result.statistics else {},
                details=(result.statistics.details if result.statistics else None) or {},
            )
        else:
            meta["message"] = (result.debug_message or "render failed")[:300]
    except BaseException as error:  # a single bad sample must not stop the batch
        meta["message"] = f"{type(error).__name__}: {error}"[:300]
    finally:
        signal.alarm(0)
        for leftover in glob.glob(glob.escape(work_base) + "*"):
            with contextlib.suppress(OSError):
                os.remove(leftover)
    meta["seconds"] = round(time.time() - started, 2)
    return meta


def _load_rows(path: str) -> list:
    if path.endswith(".parquet"):
        import pandas as pd

        frame = pd.read_parquet(path)
        columns = [name for name in ("uid", "renderer", "code", "category") if name in frame.columns]
        return frame[columns].to_dict("records")
    with open(path, "r", encoding="utf-8") as file:
        return [json.loads(line) for line in file if line.strip()]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--input", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--settings", default=None, help="tool settings file (default: the one of the package)")
    parser.add_argument("--seed", default="", help="changes the setting drawn for every uid")
    parser.add_argument("--no-themes", action="store_true", help="render everything with the default tool configuration")
    parser.add_argument("--workers", type=int, default=max(1, multiprocessing.cpu_count() - 2))
    parser.add_argument("--timeout", type=int, default=240, help="seconds per image")
    parser.add_argument("--limit", type=int, default=0)
    args = parser.parse_args()

    os.makedirs(args.output_dir, exist_ok=True)
    meta_path = os.path.join(args.output_dir, "render_meta.jsonl")
    done = set()
    if os.path.isfile(meta_path):
        with open(meta_path, "r", encoding="utf-8") as file:
            done = {json.loads(line)["uid"] for line in file if line.strip()}
    rows = [row for row in _load_rows(args.input) if str(row["uid"]) not in done]
    # interleave the renderers: mixes fast and slow tools and spreads the load of the browser based ones
    rows.sort(key=lambda row: hash((str(row["uid"]), args.seed)))
    if args.limit:
        rows = rows[: args.limit]
    print(f"{len(done)} rows already rendered, {len(rows)} to do, {args.workers} workers", flush=True)

    started, ok = time.time(), 0
    init_args = (args.output_dir, args.settings, args.seed, not args.no_themes, args.timeout)
    with multiprocessing.Pool(args.workers, initializer=_init, initargs=init_args, maxtasksperchild=300) as pool:
        with open(meta_path, "a", encoding="utf-8") as file:
            for count, meta in enumerate(pool.imap_unordered(_render, rows, chunksize=2), start=1):
                file.write(json.dumps(meta, ensure_ascii=False) + "\n")
                ok += meta["success"]
                if count % 500 == 0 or count == len(rows):
                    file.flush()
                    rate = count / (time.time() - started)
                    print(f"{count}/{len(rows)} ok={ok} failed={count - ok} {rate:.1f}/s eta={(len(rows) - count) / rate / 3600:.1f}h", flush=True)
    owner = os.environ.get("HOST_UID")
    if owner:  # running as root in a container: hand the files back to the host user
        os.system(f"chown -R {owner}:{os.environ.get('HOST_GID', owner)} {args.output_dir}")


if __name__ == "__main__":
    main()

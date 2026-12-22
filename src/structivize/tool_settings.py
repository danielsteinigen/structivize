"""Themed tool settings for rendering the same code with different looks.

`renderers/tool_settings.json` holds a list of settings per renderer. Every setting is `{<tool>: {<config>}, "tier": <tier>}`
with the tiers

- `preferred`: clean, light, professional looks,
- `alternative`: acceptable variety (coloured, pastel, other layouts),
- `dark`: dark backgrounds with sufficient contrast.

`select_tool_setting` draws one setting for a sample. The draw is deterministic for a given key (e.g. the sample id), so a
dataset can be re-rendered reproducibly, and the share of each tier follows `_tier_weights` of the settings file.
"""

import hashlib
import json
from pathlib import Path
from typing import Optional

DEFAULT_PATH = Path(__file__).parent / "renderers" / "tool_settings.json"
DEFAULT_TIER_WEIGHTS = {"preferred": 0.55, "alternative": 0.25, "dark": 0.20}
_CACHE = {}


def load_tool_settings(path: Optional[str] = None) -> dict:
    path = str(path or DEFAULT_PATH)
    if path not in _CACHE:
        with open(path, "r", encoding="utf-8") as file:
            _CACHE[path] = json.load(file)
    return _CACHE[path]


def _unit_interval(*parts: str) -> float:
    digest = hashlib.sha256("\x1f".join(parts).encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big") / 2**64


def tool_config_of(setting: dict) -> tuple[str, dict]:
    """Split a setting into (tool name, tool_configs argument of the renderer)."""
    tool_configs = {key: value for key, value in setting.items() if isinstance(value, dict)}
    return next(iter(tool_configs)), tool_configs


def select_tool_setting(
    renderer: str,
    key: str,
    settings: Optional[dict] = None,
    tier_weights: Optional[dict] = None,
    seed: str = "",
) -> Optional[dict]:
    """Draw the setting for `key` (deterministic). Returns None if the renderer has no settings.

    Result: {"tool": str, "tool_configs": dict, "tier": str, "index": int}
    """
    settings = settings or load_tool_settings()
    candidates = settings.get(renderer)
    if not candidates:
        return None
    weights = dict(DEFAULT_TIER_WEIGHTS)
    file_weights = settings.get("_tier_weights", {})
    weights.update({k: v for k, v in file_weights.get("default", {}).items()})
    weights.update({k: v for k, v in file_weights.get(renderer, {}).items()})
    if tier_weights:
        weights.update(tier_weights)

    by_tier = {}
    for index, setting in enumerate(candidates):
        by_tier.setdefault(setting.get("tier", "preferred"), []).append(index)
    tiers = [tier for tier in by_tier if weights.get(tier, 0) > 0] or list(by_tier)
    total = sum(weights.get(tier, 1.0) for tier in tiers)

    draw = _unit_interval(seed, renderer, str(key), "tier") * total
    chosen = tiers[-1]
    for tier in tiers:
        draw -= weights.get(tier, 1.0)
        if draw < 0:
            chosen = tier
            break
    indices = by_tier[chosen]
    index = indices[int(_unit_interval(seed, renderer, str(key), "setting") * len(indices)) % len(indices)]
    tool, tool_configs = tool_config_of(candidates[index])
    return {"tool": tool, "tool_configs": tool_configs, "tier": chosen, "index": index}

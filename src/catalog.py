"""
catalog.py
----------
Loads and validates YAML metric definitions from data/metrics/*.yaml.

Each metric YAML file contains a top-level key `metrics:` with a list of
metric definitions.  Required keys per metric:

    name        : str   – unique snake_case identifier
    label       : str   – human-readable display name
    owner       : str   – email / team
    grain       : str   – aggregation grain (all_time, daily, monthly, …)
    description : str   – what the metric measures
    sql         : str   – single-SELECT SQL returning a column named `value`
    caveats     : list  – known gotchas / limitations
    tags        : list  – searchable tags

Optional:
    fixture_key : str   – key in expected_results.json (defaults to name)
    unit        : str   – display unit (e.g. "USD", "%", "count")
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

METRICS_DIR = Path(__file__).resolve().parents[1] / "data" / "metrics"
REQUIRED_KEYS = {"name", "label", "owner", "grain", "description", "sql", "caveats", "tags"}


class MetricDefinitionError(ValueError):
    pass


def _validate(m: dict, source: str) -> None:
    missing = REQUIRED_KEYS - m.keys()
    if missing:
        raise MetricDefinitionError(
            f"Metric '{m.get('name', '?')}' in {source} missing required keys: {missing}"
        )
    if not m["sql"].strip().upper().startswith("SELECT"):
        raise MetricDefinitionError(
            f"Metric '{m['name']}' sql must be a SELECT statement."
        )


def load_metrics(metrics_dir: Path = METRICS_DIR) -> list[dict[str, Any]]:
    """Load all *.yaml files from metrics_dir and return a flat list of metric dicts."""
    all_metrics: list[dict] = []
    for yaml_file in sorted(metrics_dir.glob("*.yaml")):
        raw = yaml.safe_load(yaml_file.read_text(encoding="utf-8"))
        for m in raw.get("metrics", []):
            _validate(m, yaml_file.name)
            m.setdefault("fixture_key", m["name"])
            m.setdefault("unit", "")
            m["source_file"] = yaml_file.name
            all_metrics.append(m)
    return all_metrics


def metrics_by_name(metrics: list[dict]) -> dict[str, dict]:
    return {m["name"]: m for m in metrics}


def metrics_by_tag(metrics: list[dict], tag: str) -> list[dict]:
    return [m for m in metrics if tag in m.get("tags", [])]


def all_tags(metrics: list[dict]) -> list[str]:
    tags: set[str] = set()
    for m in metrics:
        tags.update(m.get("tags", []))
    return sorted(tags)


def all_owners(metrics: list[dict]) -> list[str]:
    return sorted({m["owner"] for m in metrics})

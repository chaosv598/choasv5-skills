#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: Copyright contributors to the vLLM-Ascend project
"""Build the dataset behind the vLLM-Ascend Nightly performance dashboard.

The dashboard is a static single-page application; this script produces the one
JSON file it reads. Data comes from two places:

* the SIT case YAML files: which metrics to track, with their baselines and
  thresholds;
* the ``nightly-*.zip`` artifacts uploaded by the Nightly workflows: the
  measured throughput and accuracy values, plus the aisbench performance CSVs
  for latency.

Two data sources are supported:

``--demo-history``
    Read the benchmark JSON files in ``--artifacts-dir`` and generate a
    plausible multi-run-per-day history around the latest real measurements.
    This is what the public demo page ships with.

``--live``
    Ask the GitHub CLI for recent completed Nightly runs, download their
    benchmark artifacts (and optionally the aisbench outputs for latency), and
    merge them into the existing dataset.

Only PyYAML is required beyond the standard library.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import random
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import yaml

try:
    from zoneinfo import ZoneInfo

    BEIJING = ZoneInfo("Asia/Shanghai")
except Exception:  # pragma: no cover - missing tzdata on minimal images
    BEIJING = timezone(timedelta(hours=8))

UTC = timezone.utc

REPO = "nv-action/vllm-benchmarks"
DEFAULT_RANGE_DAYS = 30

# Each entry describes one recipe-enabled Nightly case. The heavy lifting
# (metric list, baselines, thresholds) is read from ``case_yaml``; the spec
# only carries display metadata and the demo anchors.
CASES: list[dict[str, Any]] = [
    {
        "id": "qwen3.8-27b-w8a8-a2",
        "name": "Qwen3.8-27B-w8a8-A2",
        "short_name": "Qwen3.8-27B",
        "model": "Eco-Tech/Qwen3.8-27B-w8a8",
        "hardware": "A2",
        "hardware_label": "Ascend 910B · A2",
        "dtype": "w8a8",
        "deploy_type": "single_node",
        "deploy_label": "Single-node · TP2",
        "workflow": "schedule_nightly_test_a2.yaml",
        "workflow_label": "Nightly-A2",
        "runner": "linux-aarch64-a2b3-2",
        "artifact": "nightly-a2",
        "case_yaml": "tests/SIT/cases/models/configs/Qwen/Qwen3.8-27B-w8a8-A2.yaml",
        "config_name": "Qwen3.8-27B-w8a8-A2",
        "stage_labels": {"perf": "128k · prefix 90 · bs 6"},
        "kpis": ["perf.ott", "perf.itt", "perf.ttft", "perf.tpot", "perf.ttt"],
        "overview_primary": "perf.ott",
        "overview_secondary": "perf.itt",
        "overview_latency": "perf.tpot",
        "demo": {
            "result_dir": "a2",
            "result_file": "main-Qwen3.8-27B-w8a8-A2.json",
            "latency_dir": "a2ais",
            "latency": {
                "perf": {"ttft": 1628.2, "tpot": 22.0, "itl": 59.0, "e2el": 24151.8}
            },
            "run": {
                "id": "50076186426",
                "timestamp": "2026-12-17T15:09:49Z",
                "url": "https://github.com/nv-action/vllm-benchmarks/actions/runs/50076186426",
            },
        },
    },
    {
        "id": "deepseek-v4-flash-w8a8-a3",
        "name": "DeepSeek-V4-Flash-W8A8-A3",
        "short_name": "DeepSeek-V4-Flash",
        "model": "Eco-Tech/DeepSeek-V4-Flash-w8a8-mtp",
        "hardware": "A3-560T",
        "hardware_label": "Ascend 910C · A3-560T",
        "dtype": "w8a8",
        "deploy_type": "single_node",
        "deploy_label": "Single-node · DP4 TP4",
        "workflow": "schedule_nightly_test_a3_560t.yaml",
        "workflow_label": "Nightly-A3-560T",
        "runner": "linux-aarch64-a3-800i-16",
        "artifact": "nightly-a3-560t",
        "case_yaml": "tests/SIT/cases/models/configs/DeepSeek/DeepSeek-V4-Flash-W8A8-A3.yaml",
        "config_name": "DeepSeek-V4-Flash-W8A8-A3",
        "stage_labels": {"perf": "32k · bs 16 · 64 prompts", "acc-gpqa": "GPQA accuracy"},
        "kpis": ["perf.ott", "perf.itt", "perf.ttft", "perf.tpot", "acc-gpqa.accuracy"],
        "overview_primary": "perf.ott",
        "overview_secondary": "perf.itt",
        "overview_latency": "perf.tpot",
        "demo": {
            "result_dir": "a3",
            "result_file": "main-DeepSeek-V4-Flash-W8A8-A3.json",
            "latency_dir": "a3ais",
            "latency": {
                "perf": {"ttft": 7836.6, "tpot": 46.6, "itl": 90.4, "e2el": 55502.0}
            },
            "run": {
                "id": "50076193420",
                "timestamp": "2026-12-17T15:35:32Z",
                "url": "https://github.com/nv-action/vllm-benchmarks/actions/runs/50076193420",
            },
        },
    },
    {
        "id": "qwen3.6-27b-w8a8c8-a5",
        "name": "qwen3.6-27B-w8a8c8-A5",
        "short_name": "Qwen3.6-27B",
        "model": "Eco-Tech/Qwen3.6-27B-w8a8c8-mxfp8",
        "hardware": "A5",
        "hardware_label": "Ascend 950DT · A5",
        "dtype": "w8a8",
        "deploy_type": "single_node",
        "deploy_label": "Single-node · TP1",
        "workflow": "schedule_nightly_test_a5.yaml",
        "workflow_label": "Nightly-A5",
        "runner": "linux-aarch64-a5-fed-8",
        "artifact": "nightly-a5",
        "case_yaml": "tests/SIT/cases/models/configs/Qwen/qwen3.6-27B-w8a8c8-A5.yaml",
        "config_name": "qwen3.6-27B-w8a8c8-A5",
        "stage_labels": {"perf": "128k · prefix 90 · bs 16"},
        "kpis": ["perf.ott", "perf.itt", "perf.ttft", "perf.tpot", "perf.ttt"],
        "overview_primary": "perf.ott",
        "overview_secondary": "perf.itt",
        "overview_latency": "perf.tpot",
        "note": "The newest scheduled A5 run is still queued; the latest completed result is from 2026-12-10.",
        "demo": {
            "result_dir": "a5qwen36",
            "result_file": "main-qwen3.6-27B-w8a8c8-A5.json",
            "latency_dir": None,
            "latency": {
                "perf": {"ttft": 2350.0, "tpot": 26.0, "itl": 27.5, "e2el": 28800.0}
            },
            "run": {
                "id": "48516358414",
                "timestamp": "2026-12-10T10:11:21Z",
                "url": "https://github.com/nv-action/vllm-benchmarks/actions/runs/48516358414",
            },
        },
    },
    {
        "id": "qwen4-35b-a3b-w4a8c8-a5-pd",
        "name": "Qwen4-35B-A3B-W4A8C8-A5-PD",
        "short_name": "Qwen4-35B-PD",
        "model": "Eco-Tech/Qwen4-35B-A3B-w4a8c8-mxfp",
        "hardware": "A5",
        "hardware_label": "Ascend 950DT · A5",
        "dtype": "w4a8c8",
        "deploy_type": "pd_cluster",
        "deploy_label": "Single-node PD · 1P1D (2 NPU)",
        "workflow": "schedule_nightly_test_a5.yaml",
        "workflow_label": "Nightly-A5",
        "runner": "linux-aarch64-a5-8",
        "artifact": "nightly-a5",
        "case_yaml": "tests/SIT/cases/models/configs/Qwen/Qwen4-35B-A3B-W4A8C8-A5-PD.yaml",
        "config_name": "Qwen4-35B-A3B-W4A8C8-A5-PD",
        "stage_labels": {
            "prefill_16k": "Prefill 16k",
            "prefill_128k_prefix90": "Prefill 128k (prefix 90)",
            "decode_16k_low_latency": "Decode 16k (low latency)",
            "decode_128k_low_latency": "Decode 128k (low latency)",
            "perf_TPOT20_16k_1": "PD E2E 16k (TPOT ≤ 20 ms)",
            "perf_TPOT20_128k_1_prefix90": "PD E2E 128k (prefix 90)",
            "acc-gpqa": "GPQA accuracy",
        },
        "kpis": [
            "prefill_16k.itt",
            "prefill_128k_prefix90.itt",
            "decode_16k_low_latency.ott",
            "decode_128k_low_latency.ott",
            "perf_TPOT20_16k_1.ott",
            "perf_TPOT20_128k_1_prefix90.ott",
            "perf_TPOT20_16k_1.tpot",
            "acc-gpqa.accuracy",
        ],
        "overview_primary": "perf_TPOT20_16k_1.ott",
        "overview_secondary": "prefill_128k_prefix90.itt",
        "overview_latency": "perf_TPOT20_16k_1.tpot",
        "demo": {
            "result_dir": "a5qwen4",
            "result_file": "main-Qwen4-35B-A3B-W4A8C8-A5-PD.json",
            "latency_dir": None,
            "latency": {
                "prefill_16k": {"ttft": 1180.0},
                "prefill_128k_prefix90": {"ttft": 3050.0},
                "decode_16k_low_latency": {
                    "ttft": 410.0,
                    "tpot": 15.8,
                    "itl": 17.2,
                    "e2el": 16250.0,
                },
                "decode_128k_low_latency": {
                    "ttft": 620.0,
                    "tpot": 16.4,
                    "itl": 17.9,
                    "e2el": 16820.0,
                },
                "perf_TPOT20_16k_1": {
                    "ttft": 1260.0,
                    "tpot": 17.1,
                    "itl": 18.2,
                    "e2el": 18450.0,
                },
                "perf_TPOT20_128k_1_prefix90": {
                    "ttft": 3580.0,
                    "tpot": 17.9,
                    "itl": 19.0,
                    "e2el": 21900.0,
                },
            },
            "run": {
                "id": "50051166528",
                "timestamp": "2026-12-17T14:31:24Z",
                "url": "https://github.com/nv-action/vllm-benchmarks/actions/runs/50051166528",
            },
        },
    },
]

THROUGHPUT_METRICS = (
    ("itt", "Input Token Throughput", "ITT"),
    ("ott", "Output Token Throughput", "OTT"),
    ("ttt", "Total Token Throughput", "TTT"),
)
LATENCY_METRICS = (
    ("ttft", "Time To First Token", "TTFT"),
    ("tpot", "Time Per Output Token", "TPOT"),
    ("itl", "Inter-Token Latency", "ITL"),
    ("e2el", "End-to-End Latency", "E2EL"),
)


# ---------------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------------


def parse_iso(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(UTC)


def beijing_date(value: datetime) -> str:
    return value.astimezone(BEIJING).date().isoformat()


def round_metric(kind: str, value: float) -> float:
    if kind == "accuracy":
        return round(value, 2)
    if kind == "latency":
        return round(value, 1)
    return round(value, 2)


def metric_passes(metric: dict[str, Any], value: float | None) -> bool | None:
    if value is None:
        return None
    baseline = metric.get("baseline")
    threshold = metric.get("threshold")
    if metric["kind"] == "accuracy":
        if baseline is None or threshold is None:
            return None
        return baseline - threshold <= value <= baseline + threshold
    if metric["kind"] == "latency":
        limit = metric.get("limit")
        if limit is None:
            return None
        return value <= limit
    if baseline is None or baseline <= 0:
        return None
    ratio = 1.0 if threshold is None else threshold
    if metric.get("direction") == "higher":
        return value >= baseline * ratio
    return value <= baseline * ratio


def run_status(metric_defs: list[dict[str, Any]], values: dict[str, float]) -> str:
    checks = [metric_passes(m, values.get(m["key"])) for m in metric_defs]
    checks = [c for c in checks if c is not None]
    if not checks:
        return "unknown"
    return "pass" if all(checks) else "fail"


def metric_def(
    stage: str,
    stage_label: str,
    kind: str,
    label: str,
    short: str,
    unit: str,
    direction: str,
    *,
    baseline: float | None,
    threshold: float | None,
    limit: float | None,
    primary: bool,
    kpi_keys: set[str],
    placeholder: bool = False,
) -> dict[str, Any]:
    key = f"{stage}.{'accuracy' if kind == 'accuracy' else short.lower()}"
    return {
        "key": key,
        "stage": stage,
        "stage_label": stage_label,
        "kind": kind,
        "label": label,
        "short": short,
        "unit": unit,
        "direction": direction,
        "baseline": baseline,
        "threshold": threshold,
        "limit": limit,
        "primary": primary,
        "kpi": key in kpi_keys,
        "placeholder": placeholder,
    }


# ---------------------------------------------------------------------------
# SIT case config -> metric definitions
# ---------------------------------------------------------------------------


def load_case_config(repo_root: Path, spec: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    path = repo_root / spec["case_yaml"]
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    test_case = data["test_cases"][0]
    return data.get("recipe") or {}, test_case.get("benchmarks") or {}


def build_metrics(spec: dict[str, Any], benchmarks: dict[str, Any]) -> list[dict[str, Any]]:
    kpi_keys = set(spec.get("kpis", []))
    metrics: list[dict[str, Any]] = []

    for stage, cfg in benchmarks.items():
        if not isinstance(cfg, dict):
            continue
        case_type = cfg.get("case_type")
        if case_type not in {"performance", "accuracy"}:
            continue
        if "warm" in stage.lower():
            continue
        stage_label = spec["stage_labels"].get(stage, stage.replace("_", " ").title())

        if case_type == "accuracy":
            metrics.append(
                metric_def(
                    stage,
                    stage_label,
                    "accuracy",
                    "Accuracy",
                    "Acc",
                    "%",
                    "higher",
                    baseline=cfg.get("baseline"),
                    threshold=cfg.get("threshold", 0.05),
                    limit=None,
                    primary=True,
                    kpi_keys=kpi_keys,
                )
            )
            continue

        prefill = stage.startswith("prefill")
        decode = stage.startswith("decode")

        if prefill:
            throughput_defs = [
                (
                    "itt",
                    "Input Token Throughput",
                    "ITT",
                    cfg.get("input_throughput_baseline"),
                    cfg.get("input_throughput_threshold"),
                    True,
                )
            ]
        else:
            baseline = cfg.get("baseline")
            if baseline is not None and float(baseline) <= 0:
                baseline = None
            throughput_defs = [
                ("ott", "Output Token Throughput", "OTT", baseline, cfg.get("threshold"), True)
            ]
            if not decode:
                throughput_defs.append(
                    ("itt", "Input Token Throughput", "ITT", None, None, False)
                )
            throughput_defs.append(
                ("ttt", "Total Token Throughput", "TTT", None, None, False)
            )

        for key, label, short, baseline, threshold, primary in throughput_defs:
            baseline_value = float(baseline) if baseline is not None else None
            metrics.append(
                metric_def(
                    stage,
                    stage_label,
                    "throughput",
                    label,
                    short,
                    "token/s",
                    "higher",
                    baseline=baseline_value,
                    threshold=float(threshold) if threshold is not None else None,
                    limit=None,
                    primary=primary,
                    kpi_keys=kpi_keys,
                    placeholder=baseline_value is not None and baseline_value <= 1.0,
                )
            )

        if prefill:
            latency_defs = [("ttft", "Time To First Token", "TTFT", None)]
        else:
            latency_defs = [
                ("ttft", "Time To First Token", "TTFT", None),
                ("tpot", "Time Per Output Token", "TPOT", cfg.get("tpot_threshold")),
                ("itl", "Inter-Token Latency", "ITL", None),
                ("e2el", "End-to-End Latency", "E2EL", None),
            ]

        for key, label, short, limit in latency_defs:
            metrics.append(
                metric_def(
                    stage,
                    stage_label,
                    "latency",
                    label,
                    short,
                    "ms",
                    "lower",
                    baseline=None,
                    threshold=None,
                    limit=float(limit) if limit is not None else None,
                    primary=False,
                    kpi_keys=kpi_keys,
                )
            )

    return metrics


# ---------------------------------------------------------------------------
# benchmark artifacts -> metric values
# ---------------------------------------------------------------------------


def read_perf_csv(path: Path) -> dict[str, float]:
    values: dict[str, float] = {}
    with path.open(newline="", encoding="utf-8-sig") as handle:
        for row in csv.DictReader(handle):
            name = (row.get("Performance Parameters") or "").strip()
            average = (row.get("Average") or "").strip()
            if not name or not average:
                continue
            try:
                values[name] = float(average.split()[0])
            except ValueError:
                continue
    return {
        "ttft": values.get("TTFT"),
        "tpot": values.get("TPOT"),
        "itl": values.get("ITL"),
        "e2el": values.get("E2EL"),
    }


def find_latency_csv(root: Path, benchmark_key: str) -> dict[str, float]:
    if root is None or not root.is_dir():
        return {}
    matches: list[Path] = []
    marker = f"__{benchmark_key}-"
    for path in root.rglob("gsm8k.csv"):
        if any(marker in part for part in path.parts):
            matches.append(path)
    if not matches:
        return {}
    latest = max(matches, key=lambda item: item.stat().st_mtime)
    return read_perf_csv(latest)


def demo_latency(spec: dict[str, Any], stage: str, artifacts_dir: Path) -> dict[str, float]:
    demo = spec.get("demo", {})
    latency_dir = demo.get("latency_dir")
    if latency_dir:
        parsed = find_latency_csv(artifacts_dir / latency_dir, stage)
        if parsed.get("ttft") or parsed.get("tpot"):
            return parsed
    return dict(demo.get("latency", {}).get(stage, {}))


def parse_task_values(
    artifact: dict[str, Any],
    benchmarks: dict[str, Any],
    spec: dict[str, Any],
    latency_lookup: dict[str, dict[str, float]],
) -> dict[str, float]:
    tasks = artifact.get("tasks") or []
    keys = list(benchmarks.keys())
    if len(tasks) != len(keys):
        raise ValueError(
            f"{spec['id']}: artifact has {len(tasks)} tasks but the case YAML has {len(keys)} benchmarks"
        )

    values: dict[str, float] = {}
    for stage, task in zip(keys, tasks):
        cfg = benchmarks[stage]
        case_type = cfg.get("case_type")
        if case_type == "curl_cmd" or "warm" in stage.lower():
            continue
        metrics = task.get("metrics") or {}
        if case_type == "accuracy":
            value = metrics.get("accuracy")
            if value is not None:
                values[f"{stage}.accuracy"] = round(float(value), 2)
            continue
        for short, api_key in (
            ("itt", "Input_Token_Throughput(ITT)"),
            ("ott", "Output_Token_Throughput(OTT)"),
            ("ttt", "Total_Token_Throughput(TTT)"),
        ):
            value = metrics.get(api_key)
            if value is not None:
                values[f"{stage}.{short}"] = round(float(value), 2)
        latency = latency_lookup.get(stage, {})
        for short in ("ttft", "tpot", "itl", "e2el"):
            value = latency.get(short)
            if value:
                values[f"{stage}.{short}"] = round(float(value), 1)
    return values


def make_run(
    *,
    run_id: str,
    timestamp: str,
    values: dict[str, float],
    commit: str,
    vllm_version: str,
    url: str | None,
    synthetic: bool,
) -> dict[str, Any]:
    parsed = parse_iso(timestamp)
    return {
        "id": run_id,
        "timestamp": parsed.isoformat().replace("+00:00", "Z"),
        "date": beijing_date(parsed),
        "commit": commit,
        "vllm_version": vllm_version,
        "url": url,
        "synthetic": synthetic,
        "values": values,
    }


# ---------------------------------------------------------------------------
# demo history
# ---------------------------------------------------------------------------


def seed_for(text: str) -> int:
    return int.from_bytes(hashlib.sha256(text.encode("utf-8")).digest()[:8], "big")


def nudge_to_pass(rng: random.Random, metric: dict[str, Any]) -> float:
    if metric["kind"] == "accuracy":
        baseline = metric["baseline"]
        tolerance = metric["threshold"] or 0.05
        return round(baseline + rng.uniform(-tolerance * 0.6, tolerance * 0.6), 2)
    if metric["kind"] == "latency":
        limit = metric["limit"]
        if limit is not None:
            return round(limit * rng.uniform(0.82, 0.97), 1)
    baseline = metric.get("baseline")
    if baseline:
        ratio = metric.get("threshold") or 1.0
        return round(baseline * ratio * rng.uniform(1.01, 1.15), 2)
    return 0.0


def make_fail_value(rng: random.Random, metric: dict[str, Any]) -> float:
    if metric["kind"] == "accuracy":
        return round(metric["baseline"] - metric["threshold"] - rng.uniform(0.4, 2.0), 2)
    if metric["kind"] == "latency":
        return round(metric["limit"] * rng.uniform(1.04, 1.12), 1)
    ratio = metric.get("threshold") or 1.0
    return round(metric["baseline"] * ratio * rng.uniform(0.90, 0.985), 2)


def sample_values(
    rng: random.Random,
    metrics: list[dict[str, Any]],
    anchor: dict[str, float],
) -> dict[str, float]:
    values: dict[str, float] = {}
    for metric in metrics:
        base = anchor.get(metric["key"])
        if base is None:
            continue
        if metric["kind"] == "accuracy":
            value = base + rng.gauss(0, 0.55)
            value = min(max(value, base - 1.6), base + 1.6)
        elif metric["kind"] == "throughput":
            value = base * (1 + rng.gauss(0, 0.025))
        else:
            value = base * (1 + rng.gauss(0, 0.035))
        values[metric["key"]] = round_metric(metric["kind"], max(value, 0.0))

    failing = [m for m in metrics if metric_passes(m, values.get(m["key"])) is False]
    if len(failing) > 1:
        keep = rng.choice(failing)
        for metric in failing:
            if metric is not keep:
                values[metric["key"]] = nudge_to_pass(rng, metric)
    elif not failing and rng.random() < 0.08:
        candidates = [
            m
            for m in metrics
            if metric_passes(m, values.get(m["key"])) is True and failure_is_plausible(m, anchor)
        ]
        if candidates:
            chosen = rng.choice(candidates)
            values[chosen["key"]] = make_fail_value(rng, chosen)
    return values


def failure_is_plausible(metric: dict[str, Any], anchor: dict[str, float]) -> bool:
    """Only inject failures close to the measured level.

    A2/A3 still carry an old output-throughput baseline that is far below the
    current measurement; dropping a synthetic point to that baseline would
    look like a cliff rather than a regression. Keep those charts clean and
    let accuracy/PD metrics demonstrate failing states instead.
    """
    if metric["kind"] == "accuracy":
        return True
    if metric["kind"] == "latency":
        return metric.get("limit") is not None
    baseline = metric.get("baseline")
    if baseline is None or baseline <= 0 or metric.get("placeholder"):
        return False
    current = anchor.get(metric["key"])
    return current is not None and baseline * 0.6 <= current <= baseline * 1.4


def generate_demo_history(
    spec: dict[str, Any],
    metrics: list[dict[str, Any]],
    anchor: dict[str, float],
    latest: dict[str, Any],
    days: int,
) -> list[dict[str, Any]]:
    rng = random.Random(seed_for(spec["id"]))
    latest_dt = parse_iso(latest["timestamp"])
    latest_local = latest_dt.astimezone(BEIJING)
    latest_date = latest_local.date()
    start_date = latest_date - timedelta(days=days - 1)

    runs: list[dict[str, Any]] = []
    day = start_date
    while day < latest_date:
        skip = (day.weekday() >= 5 and rng.random() < 0.25) or rng.random() < 0.06
        if not skip:
            count = 1
            if rng.random() < 0.30:
                count += 1
            if rng.random() < 0.10:
                count += 1
            for index in range(count):
                fraction = (index + rng.random()) / count
                local_ts = datetime(
                    day.year, day.month, day.day, tzinfo=BEIJING
                ) + timedelta(hours=9 + fraction * 13)
                ts = local_ts.astimezone(UTC)
                values = sample_values(rng, metrics, anchor)
                runs.append(
                    make_run(
                        run_id=f"demo-{ts:%Y%m%d-%H%M}",
                        timestamp=ts.isoformat(),
                        values=values,
                        commit=hashlib.md5(
                            f"{spec['id']}:{ts.isoformat()}".encode("utf-8")
                        ).hexdigest()[:9],
                        vllm_version=latest.get("vllm_version", "0.35.0"),
                        url=None,
                        synthetic=True,
                    )
                )
        day += timedelta(days=1)

    # A couple of earlier runs on the latest day, so the UI shows multiple runs
    # per day with the real run as the last point.
    earlier_end = latest_local - timedelta(hours=1)
    earlier_start = latest_local.replace(hour=9, minute=15, second=0, microsecond=0)
    if earlier_end > earlier_start:
        for _ in range(rng.choice([1, 1, 2])):
            offset = rng.uniform(0, max((earlier_end - earlier_start).total_seconds(), 1))
            ts = (earlier_start + timedelta(seconds=offset)).astimezone(UTC)
            runs.append(
                make_run(
                    run_id=f"demo-{ts:%Y%m%d-%H%M}",
                    timestamp=ts.isoformat(),
                    values=sample_values(rng, metrics, anchor),
                    commit=hashlib.md5(
                        f"{spec['id']}:{ts.isoformat()}".encode("utf-8")
                    ).hexdigest()[:9],
                    vllm_version=latest.get("vllm_version", "0.35.0"),
                    url=None,
                    synthetic=True,
                )
            )

    return runs


def finalize_runs(runs: list[dict[str, Any]], metrics: list[dict[str, Any]]) -> list[dict[str, Any]]:
    runs.sort(key=lambda item: item["timestamp"])
    per_date: dict[str, int] = {}
    for run in runs:
        day = run["date"]
        per_date[day] = per_date.get(day, 0) + 1
        run["run_number"] = per_date[day]
        run["status"] = run_status(metrics, run["values"])
    # Drop values that do not correspond to a tracked metric.
    metric_keys = {m["key"] for m in metrics}
    for run in runs:
        run["values"] = {k: v for k, v in run["values"].items() if k in metric_keys}
    return runs


# ---------------------------------------------------------------------------
# case assembly
# ---------------------------------------------------------------------------


def build_case(
    spec: dict[str, Any],
    repo_root: Path,
    artifacts_dir: Path,
    *,
    with_history: bool,
    days: int,
) -> dict[str, Any]:
    recipe, benchmarks = load_case_config(repo_root, spec)
    metrics = build_metrics(spec, benchmarks)
    demo = spec["demo"]
    artifact_path = artifacts_dir / demo["result_dir"] / demo["result_file"]
    artifact = json.loads(artifact_path.read_text(encoding="utf-8"))

    latency_lookup: dict[str, dict[str, float]] = {}
    for stage in benchmarks:
        latency_lookup[stage] = demo_latency(spec, stage, artifacts_dir)
    real_values = parse_task_values(artifact, benchmarks, spec, latency_lookup)
    real_run = make_run(
        run_id=demo["run"]["id"],
        timestamp=demo["run"]["timestamp"],
        values=real_values,
        commit=str(artifact.get("vllm_ascend_version", "")),
        vllm_version=str(artifact.get("vllm_version", "")),
        url=demo["run"].get("url"),
        synthetic=False,
    )

    runs: list[dict[str, Any]] = []
    if with_history:
        runs = generate_demo_history(spec, metrics, real_values, real_run, days)
    runs.append(real_run)
    runs = finalize_runs(runs, metrics)

    return {
        "id": spec["id"],
        "name": spec["name"],
        "short_name": spec["short_name"],
        "model": spec["model"],
        "hardware": spec["hardware"],
        "hardware_label": spec["hardware_label"],
        "dtype": spec["dtype"],
        "deploy_type": spec["deploy_type"],
        "deploy_label": spec["deploy_label"],
        "recipe": recipe,
        "workflow": spec["workflow"],
        "workflow_label": spec["workflow_label"],
        "runner": spec["runner"],
        "artifact": spec["artifact"],
        "case_yaml": spec["case_yaml"],
        "config_name": spec["config_name"],
        "features": artifact.get("feature") or [],
        "note": spec.get("note"),
        "kpis": spec["kpis"],
        "overview_primary": spec["overview_primary"],
        "overview_secondary": spec["overview_secondary"],
        "overview_latency": spec["overview_latency"],
        "metrics": metrics,
        "runs": runs,
    }


# ---------------------------------------------------------------------------
# live collection (GitHub CLI)
# ---------------------------------------------------------------------------


def gh(*args: str) -> str:
    result = subprocess.run(
        ["gh", *args], capture_output=True, text=True, check=False
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or f"gh {' '.join(args)} failed")
    return result.stdout


def find_result_json(root: Path, config_name: str) -> Path | None:
    if not root.exists():
        return None
    expected = f"main-{config_name}.json"
    for path in root.rglob("*.json"):
        if path.name == expected:
            return path
    return None


def download_artifact(run_id: str, name: str, dest: Path) -> Path | None:
    if dest.exists() and any(dest.iterdir()):
        return dest
    dest.mkdir(parents=True, exist_ok=True)
    try:
        gh("run", "download", run_id, "--repo", REPO, "-n", name, "-D", str(dest))
    except RuntimeError:
        return None
    return dest


def download_latency_artifacts(run_id: str, dest: Path) -> Path | None:
    if dest.exists() and any(dest.iterdir()):
        return dest
    dest.mkdir(parents=True, exist_ok=True)
    try:
        gh(
            "run",
            "download",
            run_id,
            "--repo",
            REPO,
            "-p",
            "aisbench-outputs-*",
            "-D",
            str(dest),
        )
    except RuntimeError:
        return None
    return dest


def collect_live_runs(
    cases: list[dict[str, Any]],
    repo_root: Path,
    days: int,
    workdir: Path,
    with_latency: bool,
    known_ids: dict[str, set[str]] | None = None,
) -> dict[str, list[dict[str, Any]]]:
    since = datetime.now(UTC) - timedelta(days=days)
    known = known_ids or {}
    collected: dict[str, list[dict[str, Any]]] = {case["id"]: [] for case in cases}
    downloaded: dict[tuple[str, str], Path | None] = {}

    for spec in cases:
        recipe, benchmarks = load_case_config(repo_root, spec)
        metrics = build_metrics(spec, benchmarks)
        metadata = json.loads(
            gh(
                "run",
                "list",
                "--repo",
                REPO,
                "--workflow",
                spec["workflow"],
                "--status",
                "completed",
                "--limit",
                "60",
                "--json",
                "databaseId,conclusion,createdAt,updatedAt,headSha,url,displayTitle",
            )
            or "[]"
        )
        for meta in metadata:
            updated = parse_iso(meta["updatedAt"])
            if updated < since:
                continue
            run_id = str(meta["databaseId"])
            if run_id in known.get(spec["id"], set()):
                continue
            key = (run_id, spec["artifact"])
            if key not in downloaded:
                downloaded[key] = download_artifact(
                    run_id, spec["artifact"], workdir / run_id / spec["artifact"]
                )
            artifact_root = downloaded[key]
            if artifact_root is None:
                continue
            result_path = find_result_json(artifact_root, spec["config_name"])
            if result_path is None:
                continue

            latency_lookup: dict[str, dict[str, float]] = {}
            latency_root: Path | None = None
            if with_latency:
                if (run_id, "__latency__") not in downloaded:
                    downloaded[(run_id, "__latency__")] = download_latency_artifacts(
                        run_id, workdir / run_id / "latency"
                    )
                latency_root = downloaded.get((run_id, "__latency__"))
            for stage in benchmarks:
                if latency_root is not None:
                    latency_lookup[stage] = find_latency_csv(latency_root, stage)
                else:
                    latency_lookup[stage] = {}

            artifact = json.loads(result_path.read_text(encoding="utf-8"))
            values = parse_task_values(artifact, benchmarks, spec, latency_lookup)
            run = make_run(
                run_id=run_id,
                timestamp=meta["updatedAt"],
                values=values,
                commit=str(artifact.get("vllm_ascend_version", "")),
                vllm_version=str(artifact.get("vllm_version", "")),
                url=meta.get("url"),
                synthetic=False,
            )
            run["features"] = artifact.get("feature") or []
            collected[spec["id"]].append(run)

    for case_id, runs in collected.items():
        spec = next(c for c in cases if c["id"] == case_id)
        _, benchmarks = load_case_config(repo_root, spec)
        metrics = build_metrics(spec, benchmarks)
        collected[case_id] = finalize_runs(runs, metrics)
    return collected


def merge_case_runs(
    case_out: dict[str, Any],
    live_runs: list[dict[str, Any]],
    previous: dict[str, Any] | None,
) -> dict[str, Any]:
    allowed = {m["key"] for m in case_out["metrics"]}
    merged: dict[str, dict[str, Any]] = {}
    if previous:
        for run in previous.get("runs", []):
            if run.get("synthetic"):
                continue
            merged[run["id"]] = run
    for run in live_runs:
        merged[run["id"]] = run
    runs = list(merged.values())
    for run in runs:
        run.pop("features", None)
        run["values"] = {k: v for k, v in run.get("values", {}).items() if k in allowed}
    case_out["runs"] = finalize_runs(runs, case_out["metrics"])
    return case_out


# ---------------------------------------------------------------------------
# entry point
# ---------------------------------------------------------------------------


def build_document(
    cases: list[dict[str, Any]],
    *,
    demo: bool,
    source: str,
    refresh_url: str | None,
) -> dict[str, Any]:
    total_runs = sum(len(case["runs"]) for case in cases)
    dates = {run["date"] for case in cases for run in case["runs"]}
    return {
        "schema_version": 1,
        "generated_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "timezone": "Asia/Shanghai",
        "demo": demo,
        "source": {
            "repo": REPO,
            "description": source,
            "refresh_url": refresh_url,
        },
        "summary": {
            "cases": len(cases),
            "runs": total_runs,
            "dates": len(dates),
            "latest_date": max(dates) if dates else None,
        },
        "cases": cases,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=Path("."),
        help="Root of the vllm-benchmarks checkout (contains tests/SIT/cases).",
    )
    parser.add_argument(
        "--artifacts-dir",
        type=Path,
        default=Path("artifacts"),
        help="Directory containing demo benchmark artifacts.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("dashboard/data/dashboard.json"),
        help="Path of the JSON file consumed by the dashboard.",
    )
    parser.add_argument(
        "--days", type=int, default=DEFAULT_RANGE_DAYS, help="History window in days."
    )
    parser.add_argument(
        "--demo-history",
        action="store_true",
        help="Generate multi-run-per-day demo history around the newest real run.",
    )
    parser.add_argument(
        "--live",
        action="store_true",
        help="Collect recent completed Nightly runs through the GitHub CLI.",
    )
    parser.add_argument(
        "--with-latency",
        action="store_true",
        help="Also download aisbench outputs to extract TTFT/TPOT/ITL/E2EL.",
    )
    parser.add_argument(
        "--merge",
        action="store_true",
        help="Keep non-synthetic runs from the existing output file.",
    )
    parser.add_argument(
        "--refresh-url",
        default=None,
        help="Optional URL of the workflow that refreshes the data.",
    )
    args = parser.parse_args(argv)

    if not args.demo_history and not args.live:
        parser.error("choose --demo-history or --live")

    repo_root = args.repo_root.resolve()
    previous: dict[str, Any] | None = None
    if args.merge and args.output.exists():
        previous = json.loads(args.output.read_text(encoding="utf-8"))

    cases_out: list[dict[str, Any]] = []
    live_runs: dict[str, list[dict[str, Any]]] = {}

    if args.live:
        known_ids: dict[str, set[str]] = {}
        if previous:
            for case in previous.get("cases", []):
                known_ids[case["id"]] = {
                    run["id"] for run in case.get("runs", []) if not run.get("synthetic")
                }
        with tempfile.TemporaryDirectory(prefix="nightly-artifacts-") as tmp:
            live_runs = collect_live_runs(
                CASES, repo_root, args.days, Path(tmp), args.with_latency, known_ids
            )

    for spec in CASES:
        if args.live:
            recipe, benchmarks = load_case_config(repo_root, spec)
            metrics = build_metrics(spec, benchmarks)
            case_out = {
                "id": spec["id"],
                "name": spec["name"],
                "short_name": spec["short_name"],
                "model": spec["model"],
                "hardware": spec["hardware"],
                "hardware_label": spec["hardware_label"],
                "dtype": spec["dtype"],
                "deploy_type": spec["deploy_type"],
                "deploy_label": spec["deploy_label"],
                "recipe": recipe,
                "workflow": spec["workflow"],
                "workflow_label": spec["workflow_label"],
                "runner": spec["runner"],
                "artifact": spec["artifact"],
                "case_yaml": spec["case_yaml"],
                "config_name": spec["config_name"],
                "features": sorted(
                    {
                        feature
                        for run in live_runs.get(spec["id"], [])
                        for feature in run.get("features", [])
                    }
                ),
                "note": spec.get("note"),
                "kpis": spec["kpis"],
                "overview_primary": spec["overview_primary"],
                "overview_secondary": spec["overview_secondary"],
                "overview_latency": spec["overview_latency"],
                "metrics": metrics,
                "runs": [],
            }
            previous_case = None
            if previous:
                previous_case = next(
                    (c for c in previous.get("cases", []) if c["id"] == spec["id"]),
                    None,
                )
            if not case_out["features"] and previous_case:
                case_out["features"] = previous_case.get("features", [])
            case_out = merge_case_runs(
                case_out, live_runs.get(spec["id"], []), previous_case
            )
            if not case_out["runs"] and previous_case:
                case_out["runs"] = previous_case.get("runs", [])
            cases_out.append(case_out)
        else:
            cases_out.append(
                build_case(
                    spec,
                    repo_root,
                    args.artifacts_dir.resolve(),
                    with_history=args.demo_history,
                    days=args.days,
                )
            )

    document = build_document(
        cases_out,
        demo=bool(args.demo_history and not args.live),
        source=(
            "Generated from nv-action/vllm-benchmarks Nightly artifacts and the SIT "
            "case baselines."
        ),
        refresh_url=args.refresh_url,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    js_output = args.output.with_suffix(".js")
    js_output.write_text(
        "window.__DASHBOARD_DATA__ = "
        + json.dumps(document, ensure_ascii=False, separators=(",", ":"))
        + ";\n",
        encoding="utf-8",
    )
    total = document["summary"]["runs"]
    print(
        f"Wrote {args.output} ({total} runs across {len(cases_out)} cases, "
        f"generated {document['generated_at']})"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())

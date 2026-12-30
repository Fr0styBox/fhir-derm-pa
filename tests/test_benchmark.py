# SPDX-License-Identifier: Apache-2.0
"""Smoke checks for the offline benchmark output; no wall-clock assertions."""

import importlib.util
import json
import math
import platform
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import fhir_derm_pa

from .conftest import ROOT

SCRIPT = ROOT / "scripts" / "benchmark_pipeline.py"


def _load_script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("benchmark_pipeline", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        capture_output=True,
        text=True,
        check=True,
        cwd=ROOT,
    )


def test_benchmark_json_smoke():
    result = _run("--iterations", "1", "--warmup", "0", "--json")
    report = json.loads(result.stdout)
    assert report["environment"]["python"] == platform.python_version()
    assert report["environment"]["package_version"] == fhir_derm_pa.__version__
    assert report["parameters"]["iterations"] == 1
    assert report["parameters"]["warmup"] == 0
    assert report["parameters"]["percentile"] == 95.0
    assert report["parameters"]["timer"] == "time.perf_counter_ns"
    assert set(report["results"]) == {"R4", "R5"}
    assert [Path(p).name for p in report["inputs"]["cases"]] == [
        "synthetic_psoriasis_case.json",
        "synthetic_atopic_derm_case.json",
    ]
    for version in ("R4", "R5"):
        assert set(report["results"][version]) == {"psoriasis", "atopic_derm"}
        for case in ("psoriasis", "atopic_derm"):
            stats = report["results"][version][case]
            assert set(stats) == {"build", "validate", "policy", "end_to_end"}
            for metric in stats.values():
                assert metric["iterations"] == 1
                for key in ("first_call_ms", "median_ms", "percentile_ms"):
                    value = metric[key]
                    assert isinstance(value, (int, float))
                    assert math.isfinite(value) and value >= 0


def test_benchmark_text_smoke():
    result = _run("--iterations", "1", "--warmup", "0")
    output = result.stdout
    assert "Environment-specific measurements" in output
    assert "R4 / psoriasis" in output
    assert "R5 / atopic_derm" in output
    assert "median" in output and "p95" in output and "(n=1)" in output
    assert "includes validation twice" in output


def test_percentile_nearest_rank():
    module = _load_script()
    samples = [4.0, 1.0, 3.0, 2.0]
    assert module.percentile_ms(samples, 95) == 4.0
    assert module.percentile_ms(samples, 50) == 2.0
    assert module.percentile_ms(samples, 25) == 1.0
    assert module.percentile_ms(samples, 100) == 4.0


def test_measure_and_bad_arguments():
    module = _load_script()
    stats = module.measure(lambda: None, iterations=3, warmup=1, percentile=95)
    assert stats["iterations"] == 3
    assert stats["first_call_ms"] >= 0 and stats["median_ms"] >= 0
    for call in (
        lambda: module.measure(lambda: None, iterations=0, warmup=0, percentile=95),
        lambda: module.percentile_ms([1.0], 0),
        lambda: module.percentile_ms([], 95),
    ):
        try:
            call()
        except ValueError:
            pass
        else:
            raise AssertionError("expected ValueError")
    bad = subprocess.run(
        [sys.executable, str(SCRIPT), "--iterations", "0"],
        capture_output=True,
        text=True,
        cwd=ROOT,
    )
    assert bad.returncode == 2

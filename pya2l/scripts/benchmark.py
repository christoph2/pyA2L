#!/usr/bin/env python
from __future__ import annotations

import argparse
import cProfile
import json
import os
import pstats
import statistics
import sys
import tempfile
import time
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pya2l import import_a2l
from pya2l.api.validate import Validator
from pya2l.imex import export_a2l_db, export_json_dict, open_a2l_database

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DATASETS: list[Path] = [
    PROJECT_ROOT / "examples" / "example-a2l-file.a2l",
]


@dataclass
class IterationTimings:
    import_seconds: float
    export_a2l_seconds: float
    export_json_seconds: float
    validate_seconds: float | None


def _aggregate(values: Iterable[float | None]) -> dict[str, float | None]:
    filtered = [v for v in values if v is not None]
    if not filtered:
        return {"mean": None, "median": None, "min": None, "max": None}
    return {
        "mean": statistics.mean(filtered),
        "median": statistics.median(filtered),
        "min": min(filtered),
        "max": max(filtered),
    }


def run_iteration(dataset: Path, module: str | None, loglevel: str) -> IterationTimings:
    if not dataset.exists():
        raise FileNotFoundError(f"Dataset not found: {dataset}")

    original_cwd = Path.cwd()
    with tempfile.TemporaryDirectory() as tempdir:
        os.chdir(tempdir)
        try:
            t0 = time.perf_counter()
            session = import_a2l(str(dataset), loglevel=loglevel, progress_bar=False, local=True)
            import_seconds = time.perf_counter() - t0
            session.close()
            try:
                bind = session.bind
            except Exception:  # noqa: BLE001 - best-effort cleanup; session.bind may not exist
                bind = None
            if bind is not None:
                try:
                    bind.dispose()
                except Exception:  # noqa: BLE001, S110  # nosec B110 - best-effort dispose; ignore if already closed
                    pass

            db_path = Path(tempdir) / dataset.with_suffix(".a2ldb").name
            db = open_a2l_database(db_path, loglevel)
            try:
                t1 = time.perf_counter()
                export_a2l_db(db, Path(tempdir) / "out.a2l", module)
                export_a2l_seconds = time.perf_counter() - t1

                t2 = time.perf_counter()
                json_dict = export_json_dict(db, module)
                json_to_dict_seconds = time.perf_counter() - t2

                try:
                    t3 = time.perf_counter()
                    Validator(db.session)()
                    validate_seconds = time.perf_counter() - t3
                except Exception:  # noqa: BLE001 - validation failures are reported as no timing
                    validate_seconds = None

                t4 = time.perf_counter()
                json.dumps(json_dict, ensure_ascii=False, separators=(",", ":"))
                json_serialize_seconds = time.perf_counter() - t4

                export_json_seconds = json_to_dict_seconds + json_serialize_seconds
            finally:
                db.close()
        finally:
            os.chdir(original_cwd)

    return IterationTimings(
        import_seconds=import_seconds,
        export_a2l_seconds=export_a2l_seconds,
        export_json_seconds=export_json_seconds,
        validate_seconds=validate_seconds,
    )


def run_benchmark(
    datasets: list[Path],
    iterations: int,
    module: str | None,
    loglevel: str,
    profile_dir: Path | None = None,
    profile_top: int = 20,
) -> dict[str, Any]:
    results: dict[str, Any] = {}
    for ds in datasets:
        timings: list[IterationTimings] = []
        for _ in range(iterations):
            if profile_dir:
                out_dir = profile_dir / ds.stem
                out_dir.mkdir(parents=True, exist_ok=True)
                original_cwd = Path.cwd()
                with tempfile.TemporaryDirectory() as tempdir:
                    os.chdir(tempdir)
                    try:

                        def profiled(name: str, func, out_dir: Path = out_dir):
                            pr = cProfile.Profile()
                            existing_profiler = sys.getprofile()
                            if existing_profiler is not None:
                                sys.setprofile(None)
                            try:
                                try:
                                    pr.enable()
                                    start = time.perf_counter()
                                    res = func()
                                    duration = time.perf_counter() - start
                                    pr.disable()
                                    profiling_available = True
                                except ValueError:
                                    profiling_available = False
                                    start = time.perf_counter()
                                    res = func()
                                    duration = time.perf_counter() - start
                            finally:
                                if existing_profiler is not None:
                                    sys.setprofile(existing_profiler)

                            if profiling_available:
                                stats_path = out_dir / f"{name}.pstats"
                                pr.dump_stats(stats_path)

                                text_path = out_dir / f"{name}.txt"
                                with text_path.open("w", encoding="utf-8") as fh:
                                    ps = pstats.Stats(pr, stream=fh).sort_stats("cumulative")
                                    ps.print_stats(profile_top)
                            else:
                                text_path = out_dir / f"{name}.txt"
                                text_path.write_text("Profiling skipped: another profiler is active.\n", encoding="utf-8")
                            return res, duration

                        imp_res, imp_dur = profiled(
                            "import",
                            lambda ds=ds: import_a2l(str(ds), loglevel=loglevel, progress_bar=False, local=True),
                        )
                        imp_res.close()
                        try:
                            bind = imp_res.bind
                        except Exception:  # noqa: BLE001 - best-effort cleanup
                            bind = None
                        if bind is not None:
                            try:
                                bind.dispose()
                            except Exception:  # noqa: BLE001, S110  # nosec B110 - best-effort dispose
                                pass

                        db_path = Path(tempdir) / ds.with_suffix(".a2ldb").name
                        db = open_a2l_database(db_path, loglevel)
                        try:
                            _, exp_a2l_dur = profiled(
                                "export_a2l",
                                lambda db=db, out_dir=out_dir, module=module: export_a2l_db(db, out_dir / "out.a2l", module),
                            )
                            _, json_to_dict_dur = profiled(
                                "export_json_dict",
                                lambda db=db, module=module: export_json_dict(db, module),
                            )
                            validate_dur: float | None
                            try:
                                _, validate_dur = profiled("validate", lambda db=db: Validator(db.session)())
                            except Exception:  # noqa: BLE001 - validation failures are reported as no timing
                                validate_dur = None
                            json_serialize_dur = 0.0
                        finally:
                            db.close()
                    finally:
                        os.chdir(original_cwd)

                timings.append(
                    IterationTimings(
                        import_seconds=imp_dur,
                        export_a2l_seconds=exp_a2l_dur,
                        export_json_seconds=json_to_dict_dur + json_serialize_dur,
                        validate_seconds=validate_dur,
                    )
                )
            else:
                timings.append(run_iteration(ds, module, loglevel))

        results[str(ds)] = {
            "iterations": iterations,
            "import": _aggregate(t.import_seconds for t in timings),
            "export_a2l": _aggregate(t.export_a2l_seconds for t in timings),
            "export_json": _aggregate(t.export_json_seconds for t in timings),
            "validate": _aggregate(t.validate_seconds for t in timings),
        }
    return results


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Benchmark import/export/validation flows.")
    parser.add_argument(
        "-d",
        "--dataset",
        dest="datasets",
        action="append",
        type=Path,
        help="Datasets to benchmark (A2L files). Can be given multiple times.",
    )
    parser.add_argument(
        "-n",
        "--iterations",
        dest="iterations",
        type=int,
        default=3,
        help="Number of iterations per dataset (default: 3).",
    )
    parser.add_argument(
        "-m",
        "--module",
        dest="module",
        type=str,
        default=None,
        help="Optional: restrict export to a single module.",
    )
    parser.add_argument(
        "-l",
        "--loglevel",
        dest="loglevel",
        type=str,
        default="ERROR",
        help="Log level for import/export/validation (default: ERROR).",
    )
    parser.add_argument(
        "-o",
        "--output",
        dest="output",
        type=Path,
        help="Optional JSON file to store benchmark results.",
    )
    parser.add_argument(
        "--profile-dir",
        dest="profile_dir",
        type=Path,
        help="Optional directory to store cProfile stats per dataset/step.",
    )
    parser.add_argument(
        "--profile-top",
        dest="profile_top",
        type=int,
        default=20,
        help="Number of lines to print in profile text output (default: 20).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    datasets = args.datasets or DEFAULT_DATASETS
    resolved = [d.resolve() for d in datasets]

    profile_dir = args.profile_dir.resolve() if args.profile_dir else None
    if profile_dir:
        profile_dir.mkdir(parents=True, exist_ok=True)

    results = run_benchmark(resolved, args.iterations, args.module, args.loglevel, profile_dir, args.profile_top)

    def _fmt(value: float | None) -> str:
        return "n/a" if value is None else f"{value:.4f}s"

    for path_str, data in results.items():
        print(f"Dataset: {path_str}")
        for key in ("import", "export_a2l", "export_json", "validate"):
            agg: dict[str, float | None] = data[key]
            print(
                f"  {key}: mean={_fmt(agg['mean'])} median={_fmt(agg['median'])} " f"min={_fmt(agg['min'])} max={_fmt(agg['max'])}"
            )

    if args.output:
        args.output.write_text(json.dumps(results, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()

"""Compare Groq models on the same Orders–Inventory tests, without repair retries."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import runpy
from statistics import median
import subprocess
import sys
import tempfile
from time import perf_counter
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from xml.etree import ElementTree

from benchmark_metrics import graph, image_uri, measure_suite, rate

ROOT = Path(__file__).resolve().parents[1]
MODELS = ("openai/gpt-oss-20b", "openai/gpt-oss-120b", "qwen/qwen3.8-27b")
TASKS = {
    "confirm": "Confirm and read back a successful order for at least two units. Assert its calculated total.",
    "invalid": "Reject an order with quantity zero, without contacting Inventory or saving an order.",
    "stock": "Reject an order because Inventory has insufficient stock. Check that no order is saved.",
    "network": "Handle an Inventory connection failure. Check the HTTP status and that no order is saved.",
}


def covers_task(task, case):
    order, expect = case["order"], case["expect"]
    reply = case.get("inventoryReply") or {}
    quantity = order["quantity"]
    if task == "confirm":
        body = reply.get("json")
        if not isinstance(body, dict):
            return False
        price = body.get("unitPrice")
        total = expect.get("fields", {}).get("total")
        return (quantity >= 2 and expect["status"] == 201 and expect["savedOrders"] == 1
                and expect.get("readBack") is True and reply.get("status") == 200
                and body.get("sku") == order["sku"] and body.get("quantity") == quantity
                and type(price) is int and price > 0 and type(total) is int and total == quantity * price)
    if expect["savedOrders"] != 0:
        return False
    if task == "invalid":
        return quantity == 0 and expect["status"] == 400 and not reply
    if task == "stock":
        return quantity > 0 and expect["status"] == 409 and reply.get("status") == 409
    return quantity > 0 and expect["status"] == 503 and set(reply) == {"ioError"}


def groq_models(token):
    request = Request("https://api.groq.com/openai/v1/models",
                      headers={"Authorization": f"Bearer {token}", "User-Agent": "OrdersInventoryBenchmark/1.0"})
    with urlopen(request, timeout=30) as response:
        return {model["id"] for model in json.load(response)["data"]}


def rank_models(rows):
    if len(rows) < 2 or any(row["api_errors"] or row["junit_unmeasured"] for row in rows):
        return []

    def score(row):
        coverage = row["coverage"] or {}
        faults = row["faults"] or {"detected": 0, "total": 0}
        return (rate(faults["detected"], faults["total"]),
                *(rate(coverage[k]["covered"], coverage[k]["total"]) if k in coverage else 0
                  for k in ("branch", "line")),
                rate(row["qualifying"], row["trials"]))

    best = max(map(score, rows))
    return [row["model"] for row in rows if row["qualifying"] and score(row) == best]


def measure(model, repetitions, directory, executor, renderer, command, jacoco):
    workspace = directory / "baseline"
    executor["copy_baseline"](workspace)
    target = workspace / renderer["TEST_PATH"]
    contract = json.loads(renderer["CONTRACT"].read_text(encoding="utf-8"))
    records = []
    candidates = []
    for run in range(1, repetitions + 1):
        for task, focus in TASKS.items():
            trial = directory / f"run-{run}-{task}"
            trial.mkdir()
            start = perf_counter()
            with (trial / "generation.log").open("wb") as log:
                proc = subprocess.run(
                    [sys.executable, str(ROOT / "scripts/generate-ai-scenarios.py"),
                     "--provider", "groq", "--model", model, "--focus", focus, "--max-tokens", "2048",
                     "--rate-limit-retries", "2",
                     "--output-dir", str(trial)],
                    stdout=log, stderr=subprocess.STDOUT, timeout=420)
            elapsed = round(perf_counter() - start, 3)
            record = {"run": run, "task": task, "seconds": elapsed, "exit_code": proc.returncode}
            records.append(record)
            if proc.returncode:
                record["result"] = "invalid" if proc.returncode == 3 else "api_error"
                continue
            candidate = json.loads((trial / "ai-contract.json").read_text(encoding="utf-8"))["scenarios"][0]
            # Scenario names are the only generated values changed, to avoid collisions in JUnit.
            candidate["name"] = f"{task}Run{run}"
            record.update(name=candidate["name"], result="generated", covers=covers_task(task, candidate))
            candidates.append(candidate)

    if candidates:
        contract["scenarios"] = candidates
        executor["save_json"](directory / "evaluated-contract.json", contract)
        target.write_text(renderer["render"](contract), encoding="utf-8", newline="\n")
        results = executor["execute_tests"](workspace, directory, command)
        executor["save_json"](directory / "junit-summary.json", results)
        if results["outcome"] != "build_error":
            cases = {item.get("name"): item for item in ElementTree.parse(directory / "junit.xml").getroot()}
            for record in records:
                if record["result"] != "generated":
                    continue
                test = cases.get(record["name"])
                if test is not None:
                    record["passed"] = not any(test.find(tag) is not None for tag in ("failure", "error", "skipped"))
    executor["save_json"](directory / "trials.json", records)
    completed = [r for r in records if r["result"] != "api_error"]
    successful = [r for r in completed if r.get("passed") and r.get("covers")]
    accepted = {r["name"] for r in successful}
    metrics = {"coverage": None, "faults": None}
    if accepted:
        contract["scenarios"] = [case for case in candidates if case["name"] in accepted]
        metrics = measure_suite(contract, directory / "metrics", workspace, executor, renderer, command, jacoco)
    elif all(r["result"] != "generated" or "passed" in r for r in records):
        metrics = {"coverage": None, "faults": {"detected": 0, "total": 5}}
    return {
        "model": model, "trials": len(records), "qualifying": len(successful),
        "generated": len(candidates), "junit_passed": sum(bool(r.get("passed")) for r in records),
        "api_errors": len(records) - len(completed),
        "junit_unmeasured": sum(r["result"] == "generated" and "passed" not in r for r in records),
        "median_seconds": round(median(r["seconds"] for r in completed), 2) if completed else None,
        **metrics,
    }


def update_presentation(path, report):
    page = path.read_text(encoding="utf-8")
    payload = json.dumps(report, ensure_ascii=False).replace("<", "\\u003c")
    page, count = re.subn(
        r'(<script type="application/json" id="groq-results">).*?(</script>)',
        lambda match: match[1] + payload + match[2], page, flags=re.S)
    if count != 1:
        raise ValueError("The presentation must contain exactly one groq-results element.")
    path.write_text(page, encoding="utf-8")


def local_references(directory, executor, renderer, command, jacoco):
    samples = ROOT / "demo-results/ai-generation"
    rows = []
    for i, (name, filename) in enumerate((
        ("Qwen local · brut", "qwen-raw-contract.json"),
        ("Qwen local · relu", "reviewed-contract.json"),
    ), 1):
        staging = directory / f"model-{i}"
        staging.mkdir()
        workspace = staging / "baseline"
        executor["copy_baseline"](workspace)
        contract = json.loads((samples / filename).read_text(encoding="utf-8"))
        metrics = measure_suite(contract, staging / "metrics", workspace, executor, renderer, command, jacoco)
        cases = contract["scenarios"]
        qualifying = sum(any(covers_task(task, case) for task in TASKS) for case in cases)
        rows.append({"model": name, "trials": len(cases), "qualifying": qualifying, **metrics})
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--models", nargs="+", default=MODELS)
    parser.add_argument("--repetitions", type=int, choices=range(1, 6), default=3)
    parser.add_argument("--output-dir", type=Path, default=ROOT / ".tools/groq-benchmark")
    parser.add_argument("--presentation", type=Path, help="embed measured results in the HTML deck")
    parser.add_argument("--jacoco-dir", type=Path, default=ROOT / ".tools/jacoco",
                        help="directory containing JaCoCo agent.jar and cli.jar")
    parser.add_argument("--local-reference", action="store_true", help="measure the two existing local Qwen suites")
    args = parser.parse_args()
    models = list(dict.fromkeys(args.models))
    if not args.local_reference and len(models) > 3:
        parser.error("Compare at most three distinct Groq models per benchmark.")
    token = os.getenv("GROQ_API_KEY")
    if not token and not args.local_reference:
        parser.error("Set GROQ_API_KEY in the environment before running the benchmark.")
    jacoco = args.jacoco_dir.resolve()
    if not all((jacoco / name).is_file() for name in ("agent.jar", "cli.jar")):
        parser.error("JaCoCo agent.jar and cli.jar are required in --jacoco-dir.")
    try:
        if not args.local_reference:
            missing = set(models) - groq_models(token)
            if missing:
                raise ValueError("Models unavailable for this key: " + ", ".join(sorted(missing)))
        executor = runpy.run_path(str(ROOT / "scripts/execute-ai-tests.py"))
        renderer = runpy.run_path(str(ROOT / "scripts/generate-integration-tests.py"))
        command = executor["maven_command"]()
        args.output_dir.mkdir(parents=True, exist_ok=True)
        directory = Path(tempfile.mkdtemp(prefix="benchmark-", dir=args.output_dir))
        print(f"Benchmark output: {directory}", flush=True)
        rows = local_references(directory, executor, renderer, command, jacoco) if args.local_reference else []
        if not args.local_reference:
            def compare(item):
                i, model = item
                staging = directory / f"model-{i}"
                staging.mkdir()
                row = measure(model, args.repetitions, staging, executor, renderer, command, jacoco)
                print(json.dumps(row, ensure_ascii=False), flush=True)
                return row

            with ThreadPoolExecutor(max_workers=len(models)) as pool:
                rows = list(pool.map(compare, enumerate(models, 1)))
        leaders = [] if args.local_reference else rank_models(rows)
        report = {"models": rows, "repetitions": None if args.local_reference else args.repetitions,
                  "local": args.local_reference,
                  "best": leaders[0] if len(leaders) == 1 else None, "leaders": leaders}
        executor["save_json"](directory / "benchmark.json", report)
        plot = directory / "benchmark-matplotlib.png"
        graph(rows, plot, "Suites du projet — mesures locales sur H2" if args.local_reference
              else "Benchmark Groq — Orders et Inventory")
        if args.presentation:
            update_presentation(args.presentation, {**report, "graph": image_uri(plot)})
    except HTTPError as error:
        parser.exit(1, f"Groq model discovery returned HTTP {error.code}.\n")
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        parser.exit(1, f"Benchmark failed: {error}\n")


if __name__ == "__main__":
    main()

"""Execute generated integration tests on baseline code and coordinate up to three retries."""

import argparse
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile
from xml.etree import ElementTree


ROOT = Path(__file__).resolve().parents[1]
MAX_RETRIES = 3
REPORT = "order-service/target/surefire-reports/TEST-com.example.orders.GeneratedOrderIntegrationTest.xml"


def save_json(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def copy_baseline(workspace):
    workspace.mkdir()
    shutil.copy2(ROOT / "pom.xml", workspace)
    for module in ("order-service", "inventory-service"):
        source = ROOT / module
        target = workspace / module
        shutil.copytree(source / "src", target / "src")
        shutil.copy2(source / "pom.xml", target)


def maven_command():
    tools = ROOT / ".tools"
    bundled = next(tools.glob("apache-maven-*/bin/mvn.cmd"), None) if os.name == "nt" else None
    executable = bundled or shutil.which("mvn")
    if not executable:
        raise ValueError("Maven is unavailable. Install Maven or set it on PATH.")
    command = [str(executable), "-B"]
    if bundled and (tools / "repository").is_dir():
        command += ["-o", f"-Dmaven.repo.local={tools / 'repository'}"]
    return command + ["-pl", "order-service", "-Dtest=GeneratedOrderIntegrationTest", "test"]


def execute_tests(workspace, attempt, command, env=None):
    report = workspace / REPORT
    report.unlink(missing_ok=True)
    with (attempt / "maven.log").open("wb") as log:
        result = subprocess.run(command, cwd=workspace, stdout=log, stderr=subprocess.STDOUT,
                                timeout=180, env=env)
    if not report.is_file():
        return {"outcome": "build_error", "exit_code": result.returncode}
    shutil.copy2(report, attempt / "junit.xml")
    suite = ElementTree.parse(report).getroot()
    counts = {key: int(suite.get(key, "0")) for key in ("tests", "failures", "errors", "skipped")}
    failures = {}
    for case in suite.findall("testcase"):
        issue = case.find("failure")
        if issue is None:
            issue = case.find("error")
        if issue is not None:
            failures[case.get("name")] = (issue.get("message") or issue.get("type") or "")[:400]
    if result.returncode == 0 and counts["tests"] > 0 and not any(
        counts[key] for key in ("failures", "errors", "skipped")
    ):
        outcome = "passed"
    elif result.returncode != 0 and failures:
        outcome = "failed"
    else:
        outcome = "build_error"
    return {"outcome": outcome, "counts": counts, "failures": failures}


def mock_issue(case):
    order, status = case["order"], case["expect"]["status"]
    reply = case.get("inventoryReply")
    if status == 400 and order["quantity"] < 1 and reply is not None:
        return "Remove the Inventory mock. Invalid quantity must be rejected before the call."
    if order["quantity"] < 1:
        return None
    if status in (404, 409) and (reply is None or reply.get("status") != status):
        return f"Use an Inventory mock with HTTP {status}."
    if status == 503 and (reply is None or "ioError" not in reply):
        return "Use an Inventory mock with only an ioError string."
    if status == 201:
        fields = (reply or {}).get("json", {})
        if ((reply or {}).get("status") != 200 or not isinstance(fields, dict)
                or fields.get("sku") != order["sku"] or fields.get("quantity") != order["quantity"]
                or type(fields.get("unitPrice")) is not int):
            total = case["expect"].get("fields", {}).get("total")
            price_hint = f" Use unitPrice {total // order['quantity']}." if (
                type(total) is int and total % order["quantity"] == 0
            ) else ""
            return "Use HTTP 200 with the order SKU, quantity, and an integer unitPrice." + price_hint
    return None


def preserves_test(candidate, baseline, repairable):
    def by_name(cases):
        return {case["name"]: case for case in cases}

    current, original = by_name(candidate), by_name(baseline)
    if current.keys() != original.keys():
        return False
    for name, case in original.items():
        allowed = {"inventoryReply"} if name in repairable else set()
        candidate_locked = {k: v for k, v in current[name].items() if k not in allowed}
        original_locked = {k: v for k, v in case.items() if k not in allowed}
        if json.dumps(candidate_locked, sort_keys=True) != json.dumps(original_locked, sort_keys=True):
            return False
    return True


def run(args):
    renderer = runpy.run_path(str(ROOT / "scripts/generate-integration-tests.py"))
    validate = runpy.run_path(str(ROOT / "scripts/generate-ai-scenarios.py"))["validate_scenarios"]
    contract = json.loads(renderer["CONTRACT"].read_text(encoding="utf-8"))
    command = maven_command()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    run_dir = Path(tempfile.mkdtemp(prefix="run-", dir=args.output_dir))
    workspace = run_dir / "baseline"
    copy_baseline(workspace)
    target = workspace / renderer["TEST_PATH"]
    print(f"Execution journal: {run_dir}", flush=True)
    generator = [sys.executable, str(ROOT / "scripts/generate-ai-scenarios.py"),
                 "--provider", args.provider, "--port", str(args.port), "--model", args.model]
    if args.focus:
        generator += ["--focus", args.focus]
    baseline = None
    repairable = {}
    feedback = None
    history = []
    approved = None
    for number in range(MAX_RETRIES + 1):
        attempt = run_dir / f"attempt-{number}"
        attempt.mkdir()
        scenarios = None
        if number == 0 and args.seed_contract:
            scenarios = validate(json.loads(args.seed_contract.read_text(encoding="utf-8")))
        else:
            arguments = [*generator, "--output-dir", str(attempt)]
            if feedback:
                feedback_path = attempt / "feedback.json"
                save_json(feedback_path, feedback)
                arguments += ["--feedback", str(feedback_path)]
            with (attempt / "generator.log").open("wb") as log:
                process = subprocess.run(arguments, stdout=log, stderr=subprocess.STDOUT)
            if process.returncode == 0:
                scenarios = json.loads((attempt / "ai-contract.json").read_text(encoding="utf-8"))["scenarios"]
        stop = False
        if scenarios is None:
            stop = process.returncode != 3
            result = {"outcome": "generator_error" if stop else "invalid_scenario"}
            if not stop:
                error = (attempt / "generator.log").read_text(encoding="utf-8", errors="replace")
                feedback = {**(feedback or {}), "validation": error.strip()[-400:]}
        elif baseline is not None and not preserves_test(scenarios, baseline, repairable):
            result = {"outcome": "rejected_changes"}
            feedback = {**feedback, "validation": "The response changed a test name, input, assertion, or a locked mock."}
        else:
            contract["scenarios"] = scenarios
            save_json(attempt / "ai-contract.json", contract)
            target.write_text(renderer["render"](contract), encoding="utf-8", newline="\n")
            result = execute_tests(workspace, attempt, command)
            if result["outcome"] == "passed":
                approved = run_dir / "validated-contract.json"
                save_json(approved, contract)
                stop = True
            elif result["outcome"] == "failed":
                baseline = scenarios
                repairable = {
                    case["name"]: issue for case in scenarios
                    if case["name"] in result["failures"] and (issue := mock_issue(case))
                }
                stop = set(repairable) != set(result["failures"])
                feedback = {"scenarios": scenarios, "junit": result["failures"], "allowed_repairs": repairable}
            else:
                stop = True
        history.append({"attempt": number, **result})
        save_json(run_dir / "execution-report.json",
                  {"max_retries": MAX_RETRIES, "attempts": history, "validated": bool(approved)})
        print(f"Attempt {number}/{MAX_RETRIES}: {result['outcome']}", flush=True)
        if stop:
            break
    if approved:
        print(f"Validated contract: {approved}")
    return 0 if approved else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider", choices=("local", "groq"), default="local")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--model", required=True)
    parser.add_argument("--focus", help="behavior to cover in an initial single scenario")
    parser.add_argument("--seed-contract", type=Path, help="start from existing generated scenarios")
    parser.add_argument("--output-dir", type=Path, default=ROOT / ".tools/ai-execution")
    try:
        return run(parser.parse_args())
    except (OSError, ValueError, TypeError, KeyError, subprocess.TimeoutExpired, ElementTree.ParseError) as error:
        parser.exit(1, f"Execution agent failed: {error}\n")


if __name__ == "__main__":
    sys.exit(main())

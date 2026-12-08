"""Ask a language model to design Orders–Inventory integration scenarios."""

import argparse
import json
import os
from pathlib import Path
import runpy
import time
import urllib.error
import urllib.request


ROOT = Path(__file__).resolve().parents[1]
PROMPT = """Design executable integration tests from the supplied specification.
Return only a JSON object matching the scenario schema.
When a focus is given, test only that behavior.
Choose concrete inputs and observable assertions. Include a mock for each expected dependency call.
When no focus is given, cover successful interactions, validation boundaries,
dependency errors, and incompatible responses described in the specification.
Check important response values and persisted state, in addition to status codes.
Use distinct test names and deterministic test data.
Derive expected behavior from the specification. Do not invent undocumented behavior."""


def object_schema(properties, required):
    return {"type": "object", "properties": properties,
            "required": required.split(), "additionalProperties": False}


def scenario_schema(single):
    string = {"type": "string"}
    integer = {"type": "integer"}
    status = {"type": "integer", "minimum": 100, "maximum": 599}
    order = {"sku": string, "quantity": integer}
    reply = {"type": "object", "anyOf": [
        object_schema({"status": status,
                       "json": object_schema({**order, "unitPrice": integer}, "sku quantity unitPrice"),
                       "rawBody": string}, "status"),
        object_schema({"ioError": string}, "ioError"),
    ]}
    expect = object_schema(
        {"status": status, "savedOrders": {"type": "integer", "minimum": 0, "maximum": 1},
         "fields": object_schema({**order, "total": integer, "status": string}, ""),
         "readBack": {"type": "boolean"}}, "status savedOrders")
    case = object_schema({"name": {"type": "string", "pattern": "^[a-z][A-Za-z0-9_]*$"},
                          "order": object_schema(order, "sku quantity"),
                          "inventoryReply": reply, "expect": expect}, "name order expect")
    return object_schema({"scenarios": {"type": "array", "items": case,
                                       "minItems": 1, "maxItems": 1 if single else 10}}, "scenarios")


def validate_scenarios(result):
    scenarios = result["scenarios"]
    if not isinstance(scenarios, list) or not 1 <= len(scenarios) <= 20:
        raise ValueError("expected between 1 and 20 scenarios")
    for case in scenarios:
        if set(case) - {"name", "order", "inventoryReply", "expect"}:
            raise ValueError("unexpected scenario fields")
        order = case["order"]
        if (set(order) != {"sku", "quantity"} or not isinstance(order["sku"], str)
                or not order["sku"] or type(order["quantity"]) is not int
                or not -(2**31) <= order["quantity"] < 2**31):
            raise ValueError("order must supply a SKU and a Java integer quantity")
        expect = case["expect"]
        if set(expect) - {"status", "savedOrders", "fields", "readBack"}:
            raise ValueError("unexpected assertion fields")
    return scenarios


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider", choices=("local", "groq"), default="local")
    parser.add_argument("--port", type=int, default=8080, help="local OpenAI-compatible server port")
    parser.add_argument("--model", required=True)
    parser.add_argument("--focus", help="generate one scenario for this behavior")
    parser.add_argument("--feedback", type=Path, help="JSON feedback from an execution attempt")
    parser.add_argument("--max-tokens", type=int, help="completion token budget")
    parser.add_argument("--rate-limit-retries", type=int, choices=range(3), default=0)
    parser.add_argument("--spec", type=Path, default=ROOT / "contracts/orders-inventory-rules.md",
                        help="behavior specification for the integration under test")
    parser.add_argument("--output-dir", type=Path, default=ROOT / ".tools/ai-generation")
    args = parser.parse_args()
    generator = runpy.run_path(str(ROOT / "scripts/generate-integration-tests.py"))
    contract = json.loads(generator["CONTRACT"].read_text(encoding="utf-8"))
    contract.pop("scenarios")
    schema = scenario_schema(bool(args.focus))
    try:
        specification = args.spec.read_text(encoding="utf-8")
        feedback = args.feedback.read_text(encoding="utf-8") if args.feedback else None
    except OSError as error:
        parser.error(str(error))
    task = f"Generate one scenario for this behavior: {args.focus}" if args.focus else "Generate a suite."
    context = f"{task}\n\nAPI contract:\n{json.dumps(contract)}\n\nSpecification:\n{specification}"
    if feedback:
        context += ("\n\nExecution feedback:\n" + feedback +
                    "\nReturn the complete corrected scenario array. For a failing test, "
                    "keep all names, order inputs and expect objects identical. "
                    "Change only the Inventory mocks identified as inconsistent.")
    if args.provider == "groq":
        context += f"\nScenario schema:\n{json.dumps(schema)}"
    messages = [{"role": "system", "content": PROMPT},
                {"role": "user", "content": context}]
    headers = {"Content-Type": "application/json", "User-Agent": "OrdersInventoryTestGenerator/1.0"}
    endpoint = f"http://127.0.0.1:{args.port}/v1/chat/completions"
    if args.provider == "groq":
        token = os.getenv("GROQ_API_KEY")
        if not token:
            parser.error("GROQ_API_KEY is missing")
        headers["Authorization"] = f"Bearer {token}"
        endpoint = "https://api.groq.com/openai/v1/chat/completions"
    request_body = {"model": args.model, "messages": messages, "temperature": 0,
                    "response_format": {"type": "json_object"},
                    "max_tokens": args.max_tokens or (420 if args.focus else 2000)}
    if args.provider == "local":
        request_body["response_format"]["schema"] = schema
    try:
        args.output_dir.mkdir(parents=True, exist_ok=True)
        journal = {"provider": args.provider, **request_body}
        journal_path = args.output_dir / "prompt-journal.json"
        journal_path.write_text(json.dumps(journal, indent=2), encoding="utf-8")
        request = urllib.request.Request(endpoint, json.dumps(request_body).encode(), headers)
        for retry in range(args.rate_limit_retries + 1):
            try:
                with urllib.request.urlopen(request, timeout=90) as response:
                    completion = json.load(response)["choices"][0]
                break
            except urllib.error.HTTPError as error:
                if error.code != 429 or retry == args.rate_limit_retries:
                    raise
                delay = error.headers.get("Retry-After", "")
                time.sleep(min(60, max(1, float(delay))) if delay.replace(".", "", 1).isdigit() else 30)
        answer = completion["message"]["content"]
        journal.update(response=answer, finish_reason=completion.get("finish_reason"))
        journal_path.write_text(json.dumps(journal, indent=2, ensure_ascii=False), encoding="utf-8")
    except urllib.error.HTTPError as error:
        if error.code == 400:
            try:
                problem = json.load(error)
            except ValueError:
                problem = {}
            if problem.get("error", {}).get("code") == "json_validate_failed":
                parser.exit(3, "Model output did not pass provider JSON validation.\n")
        parser.exit(1, f"Model request failed: HTTP {error.code}\n")
    except (OSError, KeyError, IndexError, TypeError, ValueError) as error:
        parser.exit(1, f"Model request failed: {error}\n")
    try:
        contract["scenarios"] = validate_scenarios(json.loads(answer))
        if args.focus and len(contract["scenarios"]) != 1:
            raise ValueError("expected exactly one scenario for --focus")
        source = generator["render"](contract)
        (args.output_dir / "ai-contract.json").write_text(
            json.dumps(contract, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        (args.output_dir / generator["TEST_PATH"].name).write_text(
            source, encoding="utf-8", newline="\n")
        print(f"Generated {len(contract['scenarios'])} AI scenarios in {args.output_dir}")
    except (OSError, KeyError, IndexError, TypeError, AttributeError, ValueError) as error:
        parser.exit(3, f"Invalid model scenario: {error}\n")


if __name__ == "__main__":
    main()

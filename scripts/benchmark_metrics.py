"""Measure Java coverage and reuse the project's fault campaign."""

import base64
import os
from pathlib import Path
import re
import shutil
import subprocess
from xml.etree import ElementTree


ROOT = Path(__file__).resolve().parents[1]


def measure_suite(contract, directory, workspace, executor, renderer, command, jacoco):
    directory.mkdir()
    frozen = directory / "frozen-contract.json"
    executor["save_json"](frozen, contract)
    target = workspace / renderer["TEST_PATH"]
    target.write_text(renderer["render"](contract), encoding="utf-8", newline="\n")
    data = directory / "jacoco.exec"
    report = directory / "jacoco.xml"
    agent = f'"-javaagent:{jacoco / "agent.jar"}=destfile={data},includes=com.example.orders.*"'
    env = dict(os.environ, JDK_JAVA_OPTIONS=f'{os.getenv("JDK_JAVA_OPTIONS", "")} {agent}'.strip())
    result = executor["execute_tests"](workspace, directory, command, env=env)
    if result["outcome"] != "passed" or not data.is_file():
        raise ValueError(f"Could not measure the frozen suite. See {directory / 'maven.log'}.")
    jdk = os.getenv("JAVA_HOME")
    java = str(Path(jdk) / "bin" / ("java.exe" if os.name == "nt" else "java")) if jdk else shutil.which("java")
    if not java:
        raise ValueError("Java is required for the JaCoCo report.")
    with (directory / "jacoco.log").open("wb") as log:
        subprocess.run([java, "-jar", str(jacoco / "cli.jar"), "report", str(data),
                        "--classfiles", str(workspace / "order-service/target/classes"),
                        "--xml", str(report)], check=True, timeout=60, stdout=log, stderr=subprocess.STDOUT)
    counters = {item.get("type"): item for item in ElementTree.parse(report).getroot().findall("counter")}
    coverage = {}
    for kind in ("LINE", "BRANCH"):
        covered, missed = (int(counters[kind].get(key)) for key in ("covered", "missed"))
        coverage[kind.lower()] = {"covered": covered, "total": covered + missed}
    pwsh = shutil.which("powershell") or shutil.which("pwsh")
    if not pwsh:
        raise ValueError("PowerShell is required for the existing fault campaign.")
    fault_log = directory / "fault-campaign.log"
    with fault_log.open("wb") as log:
        run = subprocess.run([pwsh, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                              str(ROOT / "scripts/demo-faults.ps1"), "-AiContract", str(frozen),
                              "-StabilityRuns", "1"], cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, timeout=300)
    # Windows PowerShell may write a UTF-16 log when its host redirects native output.
    raw = fault_log.read_bytes()
    text = raw.decode("utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8", errors="replace")
    match = re.search(r"Evaluation complete: (\d+)/(\d+) faults detected", text)
    if run.returncode or not match:
        raise ValueError(f"Fault campaign incomplete. See {fault_log}.")
    detected, total = map(int, match.groups())
    findings = {}
    for block in re.split(r"(?m)^=== ", text)[1:]:
        case = block.split(" ===", 1)[0]
        if "DETECTED: expected assertion failure." in block:
            findings[case] = "detected"
        elif f"SURVIVED: {case}" in block:
            findings[case] = "survived"
    if len(findings) != total or list(findings.values()).count("detected") != detected:
        raise ValueError(f"Fault details do not match the summary. See {fault_log}.")
    return {"coverage": coverage, "faults": {"detected": detected, "total": total, "cases": findings}}


def rate(numerator, denominator):
    return 100 * numerator / denominator if denominator else 0


def graph(rows, path, title):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams.update({"font.family": "DejaVu Sans", "text.color": "#12314f",
                         "axes.labelcolor": "#12314f", "xtick.color": "#345c80",
                         "ytick.color": "#12314f", "axes.titleweight": "bold"})
    fig, axes = plt.subplots(1, 4, figsize=(13.2, max(2.8, 1.8 + .55 * len(rows))), layout="constrained")
    columns = ["Tests pertinents réussis", "Lignes couvertes", "Branches couvertes", "Défauts détectés"]
    for i, (axis, heading) in enumerate(zip(axes, columns)):
        axis.set_title(heading, fontsize=12)
        axis.set_xlim(0, 112)
        axis.set_xticks([0, 25, 50, 75, 100], labels=["0", "25", "50", "75", "100 %"])
        axis.set_yticks(range(len(rows)), labels=[r["model"].split("/")[-1] for r in rows] if i == 0 else [])
        axis.invert_yaxis()
        axis.grid(axis="x", color="#dfeaf5")
        axis.set_axisbelow(True)
        axis.tick_params(length=0)
        for spine in axis.spines.values():
            spine.set_visible(False)
        for index, row in enumerate(rows):
            if i == 0:
                pair = (row.get("qualifying"), row.get("trials"))
            elif i in (1, 2):
                count = (row.get("coverage") or {}).get(("line", "branch")[i - 1], {})
                pair = (count.get("covered"), count.get("total"))
            else:
                count = row.get("faults") or {}
                pair = (count.get("detected"), count.get("total"))
            n, d = pair
            if n is None or not d:
                axis.text(2, index, "Non mesuré", va="center", fontsize=9)
                continue
            percent = rate(n, d)
            axis.barh(index, percent, color=("#3478c0", "#2483aa", "#256baf", "#1a568e")[i], height=.48)
            axis.text(min(max(2, percent + 2), 101), index, f"{n}/{d}", va="center", fontsize=9)
    fig.suptitle(title, x=.02, ha="left", fontsize=16, fontweight="bold")
    fig.savefig(path, dpi=150, facecolor="#ffffff")
    plt.close(fig)


def image_uri(path):
    return "data:image/png;base64," + base64.b64encode(path.read_bytes()).decode()

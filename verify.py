"""Offline verification of the eight local portfolio entries and displayed examples."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parent
LABS = (
    "03-smart-returns", "05-data-sync", "06-crm-router", "07-lead-qualification",
    "08-data-ingestion", "09-wordpress-crm", "10-form-intake", "11-crm-evidence",
)
WORKFLOWS = {
    "07": "workflow_export.json", "08": "workflow_export.json",
    "09": "n8n/workflow.json", "10": "workflow.json",
}
PYTHON = [sys.executable, "-B"]


def require(ok, label):
    if not ok:
        raise RuntimeError(label)


def environment():
    allowed = {
        "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "PATH", "PATHEXT", "COMSPEC", "SYSTEMDRIVE",
        "USERPROFILE", "APPDATA", "LOCALAPPDATA", "PROGRAMFILES", "PROGRAMFILES(X86)",
        "NUMBER_OF_PROCESSORS", "HOME", "VIRTUAL_ENV", "LANG", "LC_ALL",
    }
    env = {key: value for key, value in os.environ.items() if key.upper() in allowed}
    env.update(PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1", PYTEST_DISABLE_PLUGIN_AUTOLOAD="1",
               SHEETS_MODE="off", SMART_RETURNS_HOSTED="0", NO_PROXY="*")
    return env


def command(folder, args, env):
    proc = subprocess.run(
        args, cwd=folder, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=100,
        encoding="utf-8", errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if proc.returncode:
        print((proc.stdout + proc.stderr)[-1800:], file=sys.stderr)
        raise RuntimeError(f"{folder.name} failed, exit {proc.returncode}")
    return proc.stdout


def load(path):
    return json.loads(path.read_bytes())


def copy_labs(work):
    ignored = shutil.ignore_patterns(
        ".git", ".env", ".env.*", "*.log", "*.sqlite*", "*.db", "__pycache__", ".pytest_cache",
        "node_modules", ".venv", "runtime", "example-output", "*.jsonl", "policy.active.json",
        "cleaned-records.json", ".tmp_test_data",
    )
    for folder in LABS:
        source = ROOT / folder
        require(source.is_dir() and source.resolve() == source, "Invalid source " + folder)
        shutil.copytree(source, work / folder, ignore=ignored)


def run_suites(wd, node, env):
    number = wd.name[:2]
    where = "tests" if number in {"03", "09"} else "."
    report = wd / "results.xml"
    command(wd, PYTHON + ["-m", "pytest", "-q", "--tb=short", "-p", "no:cacheprovider",
                          "--junitxml", str(report), where], env)
    suite = ElementTree.parse(report).getroot().find("testsuite")
    require(suite is not None and all(int(suite.get(k)) == 0 for k in ("skipped", "failures", "errors")),
            wd.name + " incomplete Python tests")
    counts = dict(python=int(suite.get("tests")), node=0)
    require(counts["python"] > 0, wd.name + " has no tests")
    if number in WORKFLOWS:
        require(load(wd / WORKFLOWS[number]).get("active") is False, "Unexpected active workflow")
        test = "tests/test_n8n_workflow.cjs" if number == "09" else "test_workflow.cjs"
        out = command(wd, [node, "--test", "--test-reporter=tap", test], env)
        stats = {k: int(v) for k, v in re.findall(r"^# (\w+) (\d+)\s*$", out, re.M)}
        require(stats.get("tests", 0) > 0 and stats.get("pass") == stats["tests"]
                and stats.get("skipped") == 0, wd.name + " incomplete workflow tests")
        counts["node"] = stats["tests"]
    return counts


def verify_examples(wd, node, env):
    number = wd.name[:2]

    def run_json(*args):
        return json.loads(command(wd, PYTHON + list(args), env))

    if number == "03":
        for script in ("app/static/app.js", "app/static/locale.js"):
            command(wd, [node, "--check", script], env)
    if number in {"03", "09"}:
        return None
    if number == "11":
        replay = run_json("replay.py")
        require(replay == load(wd / "receipts.json"), "Replay evidence mismatch")
        return replay
    if number == "05":
        actual = run_json("sync_pipeline.py")["summary"]
        matches = run_json("evidence_match.py", "n8n CRM webhooks")
        require(matches and matches[0]["number"] == "09", "Invalid recommendation")
        require(run_json("review_brief.py") == load(wd / "brief-result.json"), "Brief evidence mismatch")
    else:
        actual = run_json("demo.py")
    require(actual == load(wd / "example-result.json"), wd.name + " fixture drift")
    if number == "08":
        for sample, output in (("sample_output.csv", "transactions.csv"), ("sample_summary.md", "report.md")):
            require((wd / sample).read_text(encoding="utf-8") ==
                    (wd / "example-output" / output).read_text(encoding="utf-8"),
                    "Export drift in " + sample)
    return actual


def main():
    node = shutil.which("node")
    require(node, "Install Node.js 24 before running verification.")
    env = environment()
    results, gallery = {}, {}
    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp)
        copy_labs(work)
        for folder in LABS:
            wd = work / folder
            counts = run_suites(wd, node, env)
            example = verify_examples(wd, node, env)
            results[folder[:2]] = counts
            gallery[folder[:2]] = dict(tests=counts, folder=folder, example=example)
            print(f"{folder}  Python {counts['python']}  Node {counts['node']}", flush=True)
    for filename in ("gallery.js", "examples.js"):
        command(ROOT, [node, "--check", filename], env)
    snapshot = (ROOT / "examples.js").read_text(encoding="utf-8")
    require(snapshot.startswith("const evidence = "), "Unexpected gallery data format")
    require(json.loads(snapshot.removeprefix("const evidence = ").strip().removesuffix(";")) == gallery,
            "Review the gallery snapshot against the current suites and sample results")
    require(load(ROOT / "verification.json")["checks"] == results, "Review the verification snapshot")
    print(json.dumps(results, sort_keys=True))


if __name__ == "__main__":
    main()

"""Write the slowest tests, possible flakes, skips and missing reports to the summary and JSON.

Runs on the caller's runner with whatever `python3` it has, so keep to the standard library
and to syntax an older Python 3 accepts.
"""

import glob
import json
import os
import re
import sys
from xml.etree import ElementTree

NAME_LIMIT = 200
LIST_LIMIT = 50
RERUN_FAILURE_TAGS = {
    "flakyFailure": "fail",
    "rerunFailure": "fail",
    "flakyError": "error",
    "rerunError": "error",
}


def keep(timings, name, seconds):
    """Record a timing; a repeated test (`-count`, reruns) keeps its slowest run."""
    timings[name] = max(seconds, timings.get(name, 0.0))


def strip_params(text):
    """Drop bracketed parameter values (e.g. pytest `[param]`, Go `[type]`)."""
    while True:
        cleaned = re.sub(r"\[[^\[\]]*\]", "", text)
        if cleaned == text:
            return cleaned
        text = cleaned


def normalize_id(text):
    """Keep a test id single-line and bounded for summary output and JSON."""
    return " ".join(text.split())[:NAME_LIMIT]


def warning_text(text):
    """Sanitise text embedded in a workflow command warning."""
    return normalize_id(text).replace("%", "%25")


def read_junit(path, record):
    for case in ElementTree.parse(path).getroot().iter("testcase"):
        classname = case.get("classname", "")
        # bun puts the describe block in classname and the source file in `file`.
        file = case.get("file", "")
        raw_case_name = case.get("name", "")
        clean_case_name = strip_params(raw_case_name)
        prefix = [file if file != classname else "", classname]
        raw_name = " > ".join(p for p in (*prefix, raw_case_name) if p)
        clean_name = " > ".join(p for p in (*prefix, clean_case_name) if p)
        for child in case:
            if child.tag in RERUN_FAILURE_TAGS:
                record(
                    raw_name,
                    clean_name,
                    RERUN_FAILURE_TAGS[child.tag],
                    float(child.get("time") or 0),
                )
        if case.find("failure") is not None:
            result = "fail"
        elif case.find("error") is not None:
            result = "error"
        elif case.find("skipped") is not None:
            result = "skip"
        else:
            result = "pass"
        record(raw_name, clean_name, result, float(case.get("time") or 0))


def read_go(path, record, packages):
    events = 0
    with open(path, encoding="utf-8", errors="replace") as report:
        for line in report:
            # Build errors and other plain text can be mixed into the stream.
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if not isinstance(event, dict) or "Action" not in event:
                continue
            events += 1
            action = event["Action"]
            if action not in ("pass", "fail", "skip"):
                continue
            package = event.get("Package", "")
            test = event.get("Test")
            elapsed = event.get("Elapsed")
            if test:
                clean_test = strip_params(test)
                raw_name = f"{package} > {test}" if package else test
                clean_name = (
                    f"{package} > {clean_test}"
                    if package and clean_test
                    else (clean_test or package)
                )
                record(raw_name, clean_name, action, float(elapsed or 0))
            elif action in ("pass", "fail") and elapsed is not None:
                keep(packages, package, float(elapsed))
    if not events:
        raise ValueError("no go test events")


def cell(text):
    """Test names come from the code under test: keep them inside one table cell."""
    text = normalize_id(text)
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("|", "\\|")


def table(title, column, timings, top):
    rows = sorted(timings.items(), key=lambda item: (-item[1], item[0]))[:top]
    lines = [f"### {cell(title)}", "", f"| Time | {column} |", "| ---: | --- |"]
    lines += [f"| {seconds:.3f}s | {cell(name)} |" for name, seconds in rows]
    return "\n".join(lines) + "\n"


def bullet_section(title, items):
    shown = items[:LIST_LIMIT]
    lines = [f"### {cell(title)} ({len(items)})", ""]
    lines += [f"- {cell(item)}" for item in shown]
    if len(items) > LIST_LIMIT:
        lines.append(f"- ... and {len(items) - LIST_LIMIT} more")
    return "\n".join(lines) + "\n"


def run_metadata():
    # Exclude RUNNER_NAME: self-hosted runner names can carry host identifiers.
    runner_parts = [
        os.environ.get(name, "").strip()
        for name in ("RUNNER_ENVIRONMENT", "RUNNER_OS", "RUNNER_ARCH")
    ]
    runner_type = "/".join(part for part in runner_parts if part) or None
    shard = os.environ.get("SHARD", "").strip() or None
    commit = os.environ.get("GITHUB_SHA", "").strip() or None
    return shard, runner_type, commit


def results_file_path(title):
    explicit = os.environ.get("RESULTS_PATH", "").strip()
    if explicit:
        if "\n" in explicit or "\r" in explicit:
            raise ValueError("results path must be a single line")
        return explicit
    runner_temp = os.environ.get("RUNNER_TEMP", "").strip()
    if runner_temp and os.path.isdir(runner_temp):
        slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-") or "results"
        return os.path.join(runner_temp, f"test-timings-{slug}.json")
    return None


def write_results(path, payload):
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, "w", encoding="utf-8") as out:
        json.dump(payload, out, indent=2)
        out.write("\n")
    output_file = os.environ.get("GITHUB_OUTPUT")
    if output_file and "\n" not in path and "\r" not in path:
        with open(output_file, "a", encoding="utf-8") as out:
            out.write(f"results-path={path}\n")


def main():
    top = int(os.environ.get("TOP") or 10)
    title = os.environ.get("TITLE") or "Slowest tests"
    patterns = [p.strip() for p in os.environ.get("REPORT_PATHS", "").splitlines() if p.strip()]
    shard, runner_type, commit = run_metadata()

    missing = []
    seen = set()
    paths = []
    for pattern in patterns:
        matches = sorted(p for p in glob.glob(pattern, recursive=True) if os.path.isfile(p))
        if not matches:
            if pattern not in missing:
                missing.append(pattern)
                print(f"::warning::test-timings report not found: {warning_text(pattern)}")
            continue
        for match in matches:
            if match not in seen:
                seen.add(match)
                paths.append(match)

    tests, packages = {}, {}
    raw_records = []
    attempts = {}
    saw_fail = set()
    flaky_keys = set()
    skipped = set()

    def record(raw_name, clean_name, result, seconds):
        test_id = normalize_id(clean_name) or "<unnamed>"
        attempt = attempts.get(raw_name, 0) + 1
        attempts[raw_name] = attempt
        if result in ("fail", "error"):
            saw_fail.add(raw_name)
            keep(tests, test_id, seconds)
        elif result == "pass":
            if raw_name in saw_fail:
                flaky_keys.add(raw_name)
            keep(tests, test_id, seconds)
        elif result == "skip":
            skipped.add(test_id)
        raw_records.append(
            (
                raw_name,
                {
                    "test_id": test_id,
                    "result": result,
                    "attempt": attempt,
                    "duration_s": round(seconds, 6),
                    "shard": shard,
                    "runner_type": runner_type,
                    "commit": commit,
                    "possible_flake": False,
                },
            )
        )

    for path in paths:
        try:
            with open(path, "rb") as report:
                xml = report.read(256).lstrip(b"\xef\xbb\xbf \t\r\n").startswith(b"<")
            if xml:
                read_junit(path, record)
            else:
                read_go(path, record, packages)
        except (OSError, ValueError, ElementTree.ParseError) as error:
            # One unreadable report must not hide the others.
            print(
                f"::warning::test-timings skipped a report it could not read ({type(error).__name__})"
            )

    results = []
    possible_flakes = set()
    for raw_key, entry in raw_records:
        if raw_key in flaky_keys:
            entry["possible_flake"] = True
            possible_flakes.add(entry["test_id"])
        results.append(entry)
    possible_flakes_list = sorted(possible_flakes)

    sections = []
    if tests or packages:
        sections.append(table(title, "Test", tests, top))
        if packages:
            sections.append(table("Slowest packages", "Package", packages, top))
    else:
        sections.append(f"### {cell(title)}\n\nNo test timings found.\n")
    if possible_flakes_list:
        sections.append(bullet_section("Possible flakes", possible_flakes_list))
    if skipped:
        sections.append(bullet_section("Skipped tests", sorted(skipped)))
    if missing:
        sections.append(bullet_section("Missing reports", missing))
    summary = "\n".join(sections)

    target = os.environ.get("GITHUB_STEP_SUMMARY")
    if target:
        with open(target, "a", encoding="utf-8") as out:
            out.write(summary + "\n")
    else:
        sys.stdout.write(summary)

    try:
        out_path = results_file_path(title)
        if out_path:
            write_results(
                out_path,
                {
                    "version": 1,
                    "commit": commit,
                    "runner_type": runner_type,
                    "shard": shard,
                    "results": results,
                    "possible_flakes": possible_flakes_list,
                    "missing_reports": missing,
                },
            )
    except (OSError, ValueError) as error:
        print(f"::warning::test-timings could not write results file ({type(error).__name__})")


if __name__ == "__main__":
    main()

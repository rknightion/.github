"""Write the slowest tests of a run to the job summary.

Runs on the caller's runner with whatever `python3` it has, so keep to the standard library
and to syntax an older Python 3 accepts.
"""

import glob
import json
import os
import sys
from xml.etree import ElementTree

NAME_LIMIT = 200


def keep(timings, name, seconds):
    """Record a timing; a repeated test (`-count`, reruns) keeps its slowest run."""
    timings[name] = max(seconds, timings.get(name, 0.0))


def read_junit(path, tests):
    for case in ElementTree.parse(path).getroot().iter("testcase"):
        if case.find("skipped") is not None:
            continue
        classname = case.get("classname", "")
        # bun puts the describe block in classname and the source file in `file`.
        file = case.get("file", "")
        parts = [file if file != classname else "", classname, case.get("name", "")]
        keep(tests, " > ".join(p for p in parts if p), float(case.get("time") or 0))


def read_go(path, tests, packages):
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
            if event["Action"] not in ("pass", "fail") or "Elapsed" not in event:
                continue
            package = event.get("Package", "")
            if event.get("Test"):
                keep(tests, f"{package} > {event['Test']}", float(event["Elapsed"]))
            else:
                keep(packages, package, float(event["Elapsed"]))
    if not events:
        raise ValueError("no go test events")


def cell(text):
    """Test names come from the code under test: keep them inside one table cell."""
    text = " ".join(text.split())[:NAME_LIMIT]
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("|", "\\|")


def table(title, column, timings, top):
    rows = sorted(timings.items(), key=lambda item: (-item[1], item[0]))[:top]
    lines = [f"### {cell(title)}", "", f"| Time | {column} |", "| ---: | --- |"]
    lines += [f"| {seconds:.3f}s | {cell(name)} |" for name, seconds in rows]
    return "\n".join(lines) + "\n"


def main():
    top = int(os.environ.get("TOP") or 10)
    title = os.environ.get("TITLE") or "Slowest tests"
    patterns = [p.strip() for p in os.environ.get("REPORT_PATHS", "").splitlines() if p.strip()]
    paths = sorted({p for pattern in patterns for p in glob.glob(pattern, recursive=True)})

    tests, packages = {}, {}
    for path in paths:
        if not os.path.isfile(path):
            continue
        try:
            with open(path, "rb") as report:
                xml = report.read(256).lstrip(b"\xef\xbb\xbf \t\r\n").startswith(b"<")
            if xml:
                read_junit(path, tests)
            else:
                read_go(path, tests, packages)
        except (OSError, ValueError, ElementTree.ParseError) as error:
            # One unreadable report must not hide the others.
            print(
                f"::warning::test-timings skipped a report it could not read ({type(error).__name__})"
            )

    if tests or packages:
        summary = table(title, "Test", tests, top)
        if packages:
            summary += "\n" + table("Slowest packages", "Package", packages, top)
    else:
        summary = f"### {cell(title)}\n\nNo test timings found.\n"

    target = os.environ.get("GITHUB_STEP_SUMMARY")
    if target:
        with open(target, "a", encoding="utf-8") as out:
            out.write(summary + "\n")
    else:
        sys.stdout.write(summary)


if __name__ == "__main__":
    main()

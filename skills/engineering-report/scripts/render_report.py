"""Render model-authored engineering report data with bundled HTML templates."""

import argparse
import html
import json
import os
import sys
from pathlib import Path
from string import Template
from urllib.parse import urlsplit


TEMPLATES = Path(__file__).resolve().parents[1] / "templates"


def text(value):
    """Escape a required text slot without interpreting its business meaning."""

    if not isinstance(value, str) or not value.strip():
        raise ValueError("Report text slots require nonempty strings")
    return html.escape(value)


def items(values):
    """Render supplied facts with optional source links and no inferred conclusions."""

    if not isinstance(values, list):
        raise ValueError("Report item slots require lists")
    output = []
    for value in values:
        if isinstance(value, str):
            content = text(value)
        elif isinstance(value, dict):
            content = text(value.get("text"))
            url = value.get("url")
            if url is not None:
                if not isinstance(url, str) or urlsplit(url).scheme not in {"http", "https"}:
                    raise ValueError("Source links must use HTTP or HTTPS")
                content = f'<a href="{html.escape(url, quote=True)}" target="_blank" rel="noopener">{content}</a>'
        else:
            raise ValueError("Report items require text or a text/link object")
        output.append(f"<li>{content}</li>")
    return "".join(output) or "<li>本次检索未观察到</li>"


def render(report):
    """Fill fixed templates once so authored text cannot become markup or template slots."""
    if not isinstance(report, dict) or not isinstance(report.get("people"), list):
        raise ValueError("The report requires an object with a list of people")

    template = Template((TEMPLATES / "report.html").read_text(encoding="utf-8"))
    card = Template((TEMPLATES / "person.html").read_text(encoding="utf-8"))
    cards, labels = [], []
    for index, person in enumerate(report["people"], start=1):
        if not isinstance(person, dict):
            raise ValueError("Each person requires an object")
        slug = f"person-{index}"
        name = text(person.get("name"))
        observed = person.get("observed_completion")
        if not isinstance(observed, bool):
            raise ValueError("Each person requires an explicit observed_completion boolean")
        cards.append(
            card.substitute(
                slug=slug,
                name=name,
                status="status-ok" if observed else "status-idle",
                completed=items(person.get("completed")),
                in_progress=items(person.get("in_progress")),
                risks=text(person.get("risks")),
                comment=text(person.get("comment")),
            )
        )
        labels.append(f'<label for="f-{slug}">{name}</label>')
    return template.substitute(
        title=text(report.get("title")),
        coverage=text(report.get("coverage")),
        labels="\n".join(labels),
        cards="\n".join(cards) or "<p>本次检索没有可核实的人员活动。</p>",
    )


def main():
    """Read authored JSON from stdin and save one final file for host delivery."""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    output = Path(args.output).resolve()
    directory = os.environ.get("SOURCELENS_DELIVERABLE_DIR")
    if directory:
        output.relative_to(Path(directory).resolve())
    try:
        content = render(json.load(sys.stdin))
    except ValueError as exc:
        parser.exit(1, f"Invalid report: {exc}\n")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(content, encoding="utf-8")
    print(json.dumps({"ok": True, "file": output.name, "bytes": output.stat().st_size}))


if __name__ == "__main__":
    main()

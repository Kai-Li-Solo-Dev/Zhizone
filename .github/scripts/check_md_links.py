"""Fail if a Markdown file links to a repo file or folder that does not exist.

Checks relative links only (`[text](path)`); web links, anchors and mail links are skipped.
Usage: python .github/scripts/check_md_links.py [files...]   (default: every tracked *.md)
"""
import re
import subprocess
import sys
from pathlib import Path

LINK = re.compile(r"\]\(([^)\s]+)\)")
SKIP = re.compile(r"(https?:|mailto:|#)")
# Specs of the Markdown example products describe link syntax in prose, e.g. "[label](url)".
PLACEHOLDERS = {"url", "link", "path", "href"}


def tracked_markdown() -> list[str]:
    out = subprocess.run(["git", "-c", "core.quotePath=false", "ls-files", "-z", "*.md"],
                         capture_output=True, text=True, encoding="utf-8", check=True).stdout
    return [name for name in out.split("\0") if name]


def broken_links(path: str) -> list[str]:
    text = Path(path).read_text(encoding="utf-8")
    text = re.sub(r"```.*?```", "", text, flags=re.S)        # links inside code blocks are examples, not links
    text = re.sub(r"`[^`\n]*`", "", text)                   # same for inline code, e.g. `[text](url)` in a spec
    bad = []
    for url in LINK.findall(text):
        if SKIP.match(url) or url in PLACEHOLDERS:
            continue
        target = (Path(path).parent / url.split("#")[0]).resolve()
        if not target.exists():
            bad.append(f"{path}: {url}")
    return bad


def main(argv: list[str]) -> int:
    files = argv or tracked_markdown()
    bad = [b for f in files for b in broken_links(f)]
    print("\n".join(bad) if bad else f"OK: {len(files)} Markdown files, no broken relative links")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

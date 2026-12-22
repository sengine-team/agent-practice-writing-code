"""Extract inline and local script bodies from a single HTML file."""

from __future__ import annotations

import json
import sys
from html.parser import HTMLParser
from pathlib import Path
from typing import override


class _ScriptParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.scripts: list[dict[str, object]] = []
        self._in_script: bool = False
        self._start_line: int = 0
        self._chunks: list[str] = []
        self._src: str | None = None
        self._skip: bool = False

    @override
    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() != "script":
            return
        attr_map = {key.lower(): value for key, value in attrs}
        script_type = (attr_map.get("type") or "text/javascript").lower()
        if script_type not in {
            "text/javascript",
            "application/javascript",
            "module",
            "text/ecmascript",
            "application/ecmascript",
        }:
            self._skip = True
            self._in_script = True
            return
        self._skip = False
        self._in_script = True
        self._start_line = self.getpos()[0]
        self._chunks = []
        src = attr_map.get("src")
        self._src = src if src else None

    @override
    def handle_endtag(self, tag: str) -> None:
        if tag.lower() != "script" or not self._in_script:
            return
        if not self._skip:
            source = "".join(self._chunks)
            self.scripts.append(
                {
                    "start_line": self._start_line,
                    "src": self._src,
                    "source": source,
                }
            )
        self._in_script = False
        self._chunks = []
        self._src = None
        self._skip = False

    @override
    def handle_data(self, data: str) -> None:
        if self._in_script and not self._skip:
            self._chunks.append(data)


def extract_scripts(path: Path) -> list[dict[str, object]]:
    parser = _ScriptParser()
    parser.feed(path.read_text(encoding="utf-8"))
    parser.close()
    return parser.scripts


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: extract_html_scripts.py <file.html>", file=sys.stderr)
        return 2
    path = Path(argv[1])
    if not path.is_file():
        print(f"extract_html_scripts.py: no such file: {path}", file=sys.stderr)
        return 2
    payload = {"path": str(path), "scripts": extract_scripts(path)}
    json.dump(payload, sys.stdout)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))

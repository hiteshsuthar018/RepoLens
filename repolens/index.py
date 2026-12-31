"""Snapshot approved source files and retrieve small, auditable line spans."""

from __future__ import annotations

import hashlib
import math
import os
import re
import stat
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path, PurePosixPath
from types import MappingProxyType
from typing import Mapping

MAX_FILE_BYTES = 64 * 1024
MAX_TOTAL_BYTES = 2 * 1024 * 1024
MAX_FILES = 250
MAX_DIRS = 500
MAX_LINES = 24
MAX_RESULTS = 5
ALLOWED_SUFFIXES = {".py", ".ts", ".tsx", ".js", ".jsx", ".md", ".txt", ".toml",
                    ".yaml", ".yml", ".json", ".sql", ".html", ".css", ".go", ".rs",
                    ".java", ".sh", ".xml"}
SKIP_DIRS = {"node_modules", "vendor", "dist", "build", "__pycache__", "coverage",
             "secrets", "credentials", "keys", "private", "venv"}
SKIP_NAME = re.compile(r"(?:^|[._-])(secret|secrets|credentials?|tokens?|private[_-]?keys?|passwd|passwords?|id_rsa|id_ed25519)(?:[._-]|$)", re.I)
# Defense-in-depth, not a promise that source contains no confidential information.
SECRET_VALUE = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----|(?:gh[pousr]_[A-Za-z0-9]{25,}|AKIA[A-Z0-9]{16})"
    r"|(?:api[_-]?key|password|access[_-]?token|client[_-]?secret)\s*[:=]\s*['\"][^'\"\n]{12,}['\"]",
    re.I,
)
STOP = set("a an are as at be by can could did do does for from had has have how i in is it its me of on or our should that the their them there these this those to us was were what when where which who why will with would you your tell show explain find implemented implementation configured defined used work works code repository repo project file files".split())


def terms(value: str) -> set[str]:
    # camelCase, snake_case, and kebab-case are comparable.
    value = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", value)
    words = re.findall(r"[A-Za-z0-9]{2,}", value.lower())
    def normalize(word: str) -> str:
        if word == "maximum":
            return "max"
        if word in {"rounded", "rounding"}:
            return "round"
        if len(word) > 4 and word.endswith("ies"):
            return word[:-3] + "y"
        if len(word) > 4 and word.endswith("s") and not word.endswith("ss"):
            return word[:-1]
        return word
    return {normalize(w) for w in words if w not in STOP}


def allowed_path(path: str) -> bool:
    # Canonical relative POSIX path only, even on Windows-style user input.
    if not path or "\\" in path or "\x00" in path or ":" in path or path.startswith("/"):
        return False
    p = PurePosixPath(path)
    if str(p) != path or any(part in {".", ".."} or part.startswith(".") or
                              part.lower() in SKIP_DIRS or SKIP_NAME.search(part)
                              for part in p.parts):
        return False
    return p.suffix.lower() in ALLOWED_SUFFIXES or p.name in {"Dockerfile", "Makefile"}


def read_bounded(root_fd: int, path: str) -> bytes:
    """Open each directory relative to a trusted fd; reject symlinks and special files.

    Linux/macOS only: no path ever resolves outside the approved root after opening it.
    """
    parts = PurePosixPath(path).parts
    fd = os.dup(root_fd)
    try:
        for folder in parts[:-1]:
            nxt = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = nxt
        # O_NONBLOCK prevents a race to a named pipe from blocking the process.
        file_fd = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
        with os.fdopen(file_fd, "rb") as handle:
            info = os.fstat(handle.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_FILE_BYTES:
                raise ValueError("Not an eligible regular source file")
            data = handle.read(MAX_FILE_BYTES + 1)
            if len(data) > MAX_FILE_BYTES:
                raise ValueError("File size limit exceeded")
            return data
    finally:
        os.close(fd)


@dataclass(frozen=True)
class Citation:
    path: str
    start_line: int
    end_line: int
    quote: str
    sha256: str

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class Source:
    lines: tuple[str, ...]
    sha256: str


class SourceIndex:
    """An immutable, size-bounded snapshot. Queries never reopen the filesystem."""

    def __init__(self, sources: Mapping[str, Source]):
        self.sources = MappingProxyType(dict(sources))
        # Compute immutable lexical features once, not on every request.
        # Directory names are useful for navigation, but not evidence of a match.
        empty_terms: frozenset[str] = frozenset()
        self._line_terms = MappingProxyType({
            path: tuple(frozenset(tokens) if (tokens := terms(line)) else empty_terms
                        for line in source.lines)
            for path, source in self.sources.items()
        })
        self._file_terms = MappingProxyType({
            path: frozenset(terms(PurePosixPath(path).name))
            for path in self.sources
        })
        self._doc_terms = MappingProxyType({
            path: frozenset().union(*lines) for path, lines in self._line_terms.items()
        })
        self._frequencies = MappingProxyType(dict(Counter(
            term for tokens in self._doc_terms.values() for term in tokens
        )))

    @classmethod
    def build(cls, root: Path) -> "SourceIndex":
        if not root.is_dir():
            raise ValueError("Repository root must be a directory")
        root = root.resolve(strict=True)
        if root == Path(root.anchor) or root == Path.home().resolve():
            raise ValueError("Choose a specific approved source directory, not the filesystem or home")
        if not hasattr(os, "O_NOFOLLOW"):
            raise ValueError("Secure filesystem snapshots require Linux or macOS")
        fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        sources: dict[str, Source] = {}
        size = dirs = 0
        try:
            for directory, children, files in os.walk(root, followlinks=False):
                dirs += 1
                if dirs > MAX_DIRS:
                    break
                children[:] = sorted(c for c in children if not c.startswith(".") and
                                     c.lower() not in SKIP_DIRS and not SKIP_NAME.search(c) and
                                     not (Path(directory) / c).is_symlink())
                for name in sorted(files):
                    if len(sources) >= MAX_FILES or size >= MAX_TOTAL_BYTES:
                        return cls(sources)
                    relative = (Path(directory) / name).relative_to(root).as_posix()
                    if not allowed_path(relative):
                        continue
                    try:
                        raw = read_bounded(fd, relative)
                        decoded = raw.decode("utf-8")
                    except (UnicodeError, ValueError, OSError):
                        continue
                    if "\x00" in decoded or SECRET_VALUE.search(decoded):
                        continue
                    lines = tuple(decoded.splitlines())
                    if not lines or max(map(len, lines)) > 4000 or size + len(raw) > MAX_TOTAL_BYTES:
                        continue
                    sources[relative] = Source(lines, hashlib.sha256(raw).hexdigest())
                    size += len(raw)
        finally:
            os.close(fd)
        return cls(sources)

    def read(self, path: str, start_line: int, end_line: int) -> Citation:
        if not allowed_path(path) or path not in self.sources:
            raise ValueError("Source path is not in the approved index")
        source = self.sources[path]
        if not 1 <= start_line <= end_line <= len(source.lines) or end_line - start_line >= MAX_LINES:
            raise ValueError("Invalid or oversized line range")
        return Citation(path, start_line, end_line,
                        "\n".join(source.lines[start_line - 1:end_line]), source.sha256)

    def validate(self, citation: Citation) -> bool:
        try:
            return citation == self.read(citation.path, citation.start_line, citation.end_line)
        except (ValueError, TypeError):
            return False

    def search(self, question: str, limit: int = 3) -> list[Citation]:
        """Small lexical evidence finder. Refuse questions with weak token coverage."""
        query = terms(question)
        if not query:
            return []
        weights = {term: 1 + math.log((len(self.sources) + 1) /
                                     (self._frequencies.get(term, 0) + 1))
                   for term in query}
        minimum = 1 if len(query) == 1 else max(2, math.ceil(len(query) * 0.4))
        matches: list[tuple[float, str, int, int]] = []
        for path, line_terms in self._line_terms.items():
            if len(query & self._doc_terms[path]) < minimum:
                continue
            filename_hits = query & self._file_terms[path]
            for offset, line in enumerate(line_terms):
                if not (query & line):
                    continue
                start, end = max(0, offset - 2), min(len(line_terms), offset + 6)
                window = set().union(*line_terms[start:end])
                hit = query & window
                if len(hit) < minimum:
                    continue
                score = sum(weights[t] for t in hit)
                score += 0.55 * sum(weights[t] for t in query & line)
                # Filename evidence is a modest tie-breaker only; actual
                # source lines must satisfy the coverage requirement.
                score += 0.15 * sum(weights[t] for t in filename_hits & hit)
                matches.append((score, path, start + 1, end))
        out: list[Citation] = []
        for _, path, start, end in sorted(matches, key=lambda item: (-item[0], item[1], item[2], item[3])):
            if any(c.path == path and start <= c.end_line and c.start_line <= end for c in out):
                continue
            out.append(self.read(path, start, end))
            if len(out) >= max(1, min(MAX_RESULTS, limit)):
                break
        return out

    def inventory(self) -> list[dict]:
        return [{"path": path, "lines": len(source.lines), "sha256": source.sha256}
                for path, source in sorted(self.sources.items())]


def demo_root() -> Path:
    return Path(__file__).parent / "demo"

"""core/tasks/agents.py -- agent profiles, written as Markdown rather than code.

Upgraded v2 for Jarvis Mark 60 Multi-Division Agentic Architecture:
  - Recursive subfolder discovery (agents/<division>/*.md), skipping `_` / `.`
    directories (such as `agents/_workflows/`) and README.md.
  - TRUE LAZY LOADING for low-end hardware (e.g. Core i3 / 8 GB RAM):
      * Startup scan reads ONLY the small `--- ... ---` frontmatter header
        (~300-500 bytes per file) and records the exact byte offset of the body.
      * `repr()`, `==`, `copy()`, `deepcopy()`, `pickle`, and `registry.search()`
        NEVER trigger disk reads for lazy profiles.
      * Full Markdown instructions are read from disk on-demand ONLY when an
        agent's `.instructions` attribute is actually accessed.
      * Bounded thread-safe LRU cache (default 8 bodies, configurable via
        `JARVIS_AGENT_CACHE_MAX`) keeps RAM tiny and auto-invalidates (with
        header re-parse) if a `.md` file is edited on disk.
      * Graceful fallback if a `.md` file is removed/moved after startup.
      * Context-managed `os.scandir()` so Windows folder handles never leak.
  - 100% compatible with native Mark 60 profiles (`general.md`, `researcher.md`)
    and verbatim agency-agents profiles (Title Case names, YAML list `tools:`,
    multiline folded descriptions, nested YAML blocks like `services:`, missing
    `tools:`, and external tool aliases like WebSearch/WebFetch/Read/Write/Edit).
  - Pure ASCII log/error strings so Windows CMD (CP437/CP1252) never crashes.
"""
from __future__ import annotations

import copy as _copy
import os
import re
import threading
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path

_NAME_RE = re.compile(r"^[a-z][a-z0-9_-]{1,63}$")
MODES = ("", "agent", "research")

# Safe Mark 60 default tools assigned when an external profile omits `tools:`
DEFAULT_TOOLS: tuple[str, ...] = ("search_web", "fetch_page", "notes", "write_file")

# Translates external/Claude-style tool aliases into native Mark 60 tool names.
# Native Mark 60 tool names pass through untouched.
_TOOL_ALIASES: dict[str, str | None] = {
    "websearch": "search_web",
    "web_search": "search_web",
    "webfetch": "fetch_page",
    "web_fetch": "fetch_page",
    "write": "write_file",
    "edit": "write_file",
    "read": "notes",
    "bash": None,  # background task agents do not use raw external Bash alias
}

# Header scan safety caps so a malformed giant file never stalls startup
_MAX_HEADER_LINES = 160
_MAX_HEADER_BYTES = 16 * 1024

# Bounded thread-safe LRU cache for lazily loaded instruction bodies
try:
    _DEFAULT_CACHE_MAX = max(2, min(64, int(os.environ.get("JARVIS_AGENT_CACHE_MAX", "8"))))
except ValueError:
    _DEFAULT_CACHE_MAX = 8

_cache_lock = threading.RLock()
_body_cache: OrderedDict[tuple[str, int, int], str] = OrderedDict()
_cache_max_size: int = _DEFAULT_CACHE_MAX
_cache_hits: int = 0
_cache_misses: int = 0


def set_cache_limit(max_bodies: int) -> None:
    """Adjust max lazily loaded agent instruction bodies kept in RAM."""
    global _cache_max_size
    limit = max(1, int(max_bodies))
    with _cache_lock:
        _cache_max_size = limit
        while len(_body_cache) > _cache_max_size:
            _body_cache.popitem(last=False)


def evict_cache() -> None:
    """Free all cached instruction bodies from RAM immediately."""
    with _cache_lock:
        _body_cache.clear()


def cache_stats() -> dict[str, int]:
    """Return current lazy-load cache diagnostics."""
    with _cache_lock:
        return {
            "cached_bodies": len(_body_cache),
            "max_bodies": _cache_max_size,
            "hits": _cache_hits,
            "misses": _cache_misses,
        }


def _find_stale_cached_body(path_str: str) -> str | None:
    """If a file disappears at runtime, check if an earlier copy is still in cache."""
    with _cache_lock:
        for (p_key, _, _), text in reversed(_body_cache.items()):
            if p_key == path_str:
                return text
    return None


def _read_body_lazy(
    source_path: Path,
    body_offset: int,
    orig_mtime_ns: int = 0,
    orig_size: int = 0,
    fallback_title: str = "",
    fallback_desc: str = "",
) -> str:
    """Read an agent's instruction body from disk using a stat-validated LRU cache."""
    global _cache_hits, _cache_misses
    path_str = str(source_path)

    try:
        st = source_path.stat()
    except OSError:
        stale = _find_stale_cached_body(path_str)
        if stale is not None:
            return stale
        role = fallback_title or source_path.stem
        desc = f" {fallback_desc}" if fallback_desc else ""
        return f"Act as {role}.{desc} Complete the task thoroughly using your available tools."

    key = (path_str, st.st_mtime_ns, st.st_size)

    with _cache_lock:
        cached = _body_cache.get(key)
        if cached is not None:
            _body_cache.move_to_end(key)
            _cache_hits += 1
            return cached

    # Fast seek if file is unchanged since header scan; re-parse header boundary if edited on disk
    try:
        unchanged = (st.st_mtime_ns == orig_mtime_ns and st.st_size == orig_size)
        if unchanged and 0 < body_offset <= st.st_size:
            with source_path.open("rb") as fh:
                fh.seek(body_offset)
                raw = fh.read()
            text = raw.decode("utf-8", errors="replace").strip()
        else:
            full_text = source_path.read_text(encoding="utf-8", errors="replace").lstrip("\ufeff")
            m = re.match(r"^---\s*\r?\n.*?\r?\n---\s*(?:\r?\n|$)(.*)$", full_text, re.S)
            text = m.group(1).strip() if m else full_text.strip()
    except OSError:
        stale = _find_stale_cached_body(path_str)
        if stale is not None:
            return stale
        role = fallback_title or source_path.stem
        desc = f" {fallback_desc}" if fallback_desc else ""
        return f"Act as {role}.{desc} Complete the task thoroughly using your available tools."

    with _cache_lock:
        _cache_misses += 1
        _body_cache[key] = text
        _body_cache.move_to_end(key)
        while len(_body_cache) > _cache_max_size:
            _body_cache.popitem(last=False)
    return text


def _unquote(value: str) -> str:
    """Strip one pair of matching surrounding single or double quotes."""
    v = value.strip()
    if len(v) >= 2 and v[0] == v[-1] and v[0] in ('"', "'"):
        return v[1:-1].strip()
    return v


def _slugify(raw: str) -> str:
    """Convert any display name or filename stem into a valid Mark 60 slug."""
    s = _unquote(raw).lower().strip()
    s = s.replace("&", "-")
    s = re.sub(r"[^a-z0-9_-]+", "-", s)
    s = re.sub(r"-{2,}", "-", s).strip("-_")
    return s


def _normalize_tools(raw_tools: str, has_tools_key: bool) -> list[str]:
    """Parse and map tool names to Mark 60 tools while keeping native names intact."""
    if not has_tools_key:
        return list(DEFAULT_TOOLS)
    tokens = [t.strip().strip(",[]\"'") for t in re.split(r"[,\s]+", raw_tools) if t.strip()]
    if not tokens:
        raise ValueError("tools is empty -- an agent with no tools can only guess")

    out: list[str] = []
    seen: set[str] = set()
    for tok in tokens:
        if not tok:
            continue
        low = tok.lower()
        if low in _TOOL_ALIASES:
            mapped = _TOOL_ALIASES[low]
            if mapped and mapped not in seen:
                out.append(mapped)
                seen.add(mapped)
        else:
            if tok not in seen:
                out.append(tok)
                seen.add(tok)
    if not out:
        return list(DEFAULT_TOOLS)
    return out


class _LazyInstructionsDescriptor:
    """Data descriptor that lazy-loads instructions from disk ONLY on explicit read."""

    def __get__(self, obj: AgentProfile | None, objtype=None) -> str:
        if obj is None:
            return ""
        inline = obj.__dict__.get("_lazy_inline")
        if inline is not None:
            return inline
        if obj._source_path is not None:
            return _read_body_lazy(
                obj._source_path,
                obj._body_offset,
                obj._source_mtime_ns,
                obj._source_size,
                fallback_title=obj.title or obj.name,
                fallback_desc=obj.description,
            )
        return ""

    def __set__(self, obj: AgentProfile, value: str) -> None:
        obj.__dict__["_lazy_inline"] = value


@dataclass(repr=False, eq=False)
class AgentProfile:
    name: str
    title: str = ""
    description: str = ""
    tools: list[str] = field(default_factory=list)
    minutes: int = 10
    rounds: int = 40
    instructions: str = ""
    file: str = ""
    mode: str = ""
    category: str = ""
    color: str = ""
    emoji: str = ""
    vibe: str = ""
    _source_path: Path | None = field(default=None, repr=False, compare=False)
    _body_offset: int = field(default=0, repr=False, compare=False)
    _source_mtime_ns: int = field(default=0, repr=False, compare=False)
    _source_size: int = field(default=0, repr=False, compare=False)

    def __post_init__(self) -> None:
        # When created by parse_lazy() with _source_path and default empty instructions,
        # clear _lazy_inline to None so `.instructions` reads on-demand from disk.
        if self._source_path is not None and self.__dict__.get("_lazy_inline") == "":
            self.__dict__["_lazy_inline"] = None
        elif "_lazy_inline" not in self.__dict__:
            self.__dict__["_lazy_inline"] = ""

    def __repr__(self) -> str:
        # Never triggers a disk read!
        inline = self.__dict__.get("_lazy_inline")
        if inline is not None:
            state = f"inline:{len(inline)}ch"
        elif self._source_path is not None:
            approx = max(0, self._source_size - self._body_offset)
            state = f"lazy:~{approx}B"
        else:
            state = "empty"
        return (
            f"AgentProfile(name={self.name!r}, title={self.title!r}, "
            f"category={self.category!r}, tools={self.tools!r}, "
            f"minutes={self.minutes}, rounds={self.rounds}, "
            f"mode={self.mode!r}, instructions=<{state}>)"
        )

    def __eq__(self, other: object) -> bool:
        if self is other:
            return True
        if not isinstance(other, AgentProfile):
            return NotImplemented
        # Compare lightweight metadata first (0 disk reads)
        if (
            self.name != other.name
            or self.title != other.title
            or self.description != other.description
            or self.tools != other.tools
            or self.minutes != other.minutes
            or self.rounds != other.rounds
            or self.file != other.file
            or self.mode != other.mode
            or self.category != other.category
            or self.color != other.color
            or self.emoji != other.emoji
            or self.vibe != other.vibe
        ):
            return False
        s_in = self.__dict__.get("_lazy_inline")
        o_in = other.__dict__.get("_lazy_inline")
        if s_in is None and o_in is None:
            if (
                self._source_path == other._source_path
                and self._body_offset == other._body_offset
                and self._source_mtime_ns == other._source_mtime_ns
                and self._source_size == other._source_size
            ):
                return True
        if s_in is not None and o_in is not None:
            return s_in == o_in
        return self.instructions == other.instructions

    def __copy__(self) -> AgentProfile:
        # Preserve lazy state without touching disk
        cls = self.__class__
        dup = cls.__new__(cls)
        dup.__dict__.update(self.__dict__)
        dup.tools = list(self.tools)
        return dup

    def __deepcopy__(self, memo) -> AgentProfile:
        # Preserve lazy state without touching disk
        cls = self.__class__
        dup = cls.__new__(cls)
        memo[id(self)] = dup
        for k, v in self.__dict__.items():
            dup.__dict__[k] = _copy.deepcopy(v, memo)
        return dup

    def __getstate__(self) -> dict:
        # Pickle without triggering disk reads
        return dict(self.__dict__)

    def __setstate__(self, state: dict) -> None:
        self.__dict__.update(state)

    def __replace__(self, **changes) -> AgentProfile:
        # Python 3.13+ copy.replace() support without triggering disk reads
        dup = self.__copy__()
        for k, v in changes.items():
            if k == "instructions":
                dup.__dict__["_lazy_inline"] = v
            else:
                setattr(dup, k, v)
        return dup

    @property
    def is_loaded(self) -> bool:
        """True if instructions are inline or currently warm in the LRU cache."""
        if self.__dict__.get("_lazy_inline") is not None:
            return True
        if self._source_path is None:
            return False
        try:
            st = self._source_path.stat()
            key = (str(self._source_path), st.st_mtime_ns, st.st_size)
            with _cache_lock:
                return key in _body_cache
        except OSError:
            return False

    def preload(self) -> str:
        """Explicitly load instructions into the LRU cache and return them."""
        return self.instructions


# Bind the lazy descriptor onto AgentProfile AFTER @dataclass generates __init__
AgentProfile.instructions = _LazyInstructionsDescriptor()  # type: ignore[assignment]


# Used only when agents/ is missing or holds nothing valid, so a broken install
# still has one agent that can do something.
FALLBACK = AgentProfile(
    name="general", title="General",
    description="Any long piece of work.",
    tools=["search_web", "fetch_page", "notes", "write_file"],
    minutes=10, rounds=40,
    instructions="Carry the task through to the end with your tools, then write a clear result.",
    category="core",
)


class AgentRegistry(dict):
    """Dict of `slug -> AgentProfile` with O(1) alias resolution and lazy search.

    Behaves as a standard `dict[str, AgentProfile]` for iteration (`keys`,
    `values`, `items`, `len`) while `.get(key)` and `key in registry` also
    match Display Titles, underscore/hyphen variants, and filename stems.
    """

    def __init__(self, *args, **kwargs) -> None:
        super().__init__()
        self._aliases: dict[str, str] = {}
        self._stems: dict[str, str] = {}
        if args or kwargs:
            self.update(*args, **kwargs)

    def _index_aliases(self, key: str, profile: AgentProfile, stem: str = "") -> None:
        if stem:
            self._stems[key] = stem
        candidates = {
            key,
            key.replace("-", "_"),
            key.replace("_", "-"),
        }
        if isinstance(profile, AgentProfile):
            candidates.add(profile.name)
            candidates.add(profile.name.replace("-", "_"))
            candidates.add(profile.name.replace("_", "-"))
            if profile.title:
                candidates.add(profile.title.lower().strip())
                candidates.add(_slugify(profile.title))
            if profile.file:
                base = Path(profile.file).stem.lower()
                candidates.add(base)
                candidates.add(_slugify(base))
        effective_stem = stem or self._stems.get(key, "")
        if effective_stem:
            candidates.add(effective_stem.lower().strip())
            candidates.add(_slugify(effective_stem))
        for alias in candidates:
            if alias:
                self._aliases[alias] = key

    def _rebuild_aliases(self) -> None:
        self._aliases.clear()
        for k, v in super().items():
            self._index_aliases(k, v, stem=self._stems.get(k, ""))

    def register(self, profile: AgentProfile, stem: str = "") -> None:
        super().__setitem__(profile.name, profile)
        self._index_aliases(profile.name, profile, stem=stem)

    def __setitem__(self, key: str, value: AgentProfile) -> None:
        super().__setitem__(key, value)
        self._index_aliases(key, value)

    def __delitem__(self, key: str) -> None:
        resolved = self._resolve(key)
        if resolved is None:
            raise KeyError(key)
        super().__delitem__(resolved)
        self._stems.pop(resolved, None)
        self._rebuild_aliases()

    def pop(self, key: str, *default):
        resolved = self._resolve(key)
        if resolved is None:
            if default:
                return default[0]
            raise KeyError(key)
        val = super().pop(resolved)
        self._stems.pop(resolved, None)
        self._rebuild_aliases()
        return val

    def clear(self) -> None:
        super().clear()
        self._aliases.clear()
        self._stems.clear()

    def update(self, *args, **kwargs) -> None:
        temp = dict(*args, **kwargs)
        for k, v in temp.items():
            self[k] = v

    def copy(self) -> AgentRegistry:
        dup = AgentRegistry()
        for k, v in super().items():
            super(AgentRegistry, dup).__setitem__(k, v)
        dup._stems = dict(self._stems)
        dup._aliases = dict(self._aliases)
        return dup

    def _resolve(self, key: object) -> str | None:
        if not isinstance(key, str):
            return None
        if super().__contains__(key):
            return key
        low = key.strip().lower()
        if super().__contains__(low):
            return low
        hit = self._aliases.get(low)
        if hit and super().__contains__(hit):
            return hit
        slug = _slugify(low)
        if super().__contains__(slug):
            return slug
        hit = self._aliases.get(slug)
        if hit and super().__contains__(hit):
            return hit
        return None

    def __contains__(self, key: object) -> bool:
        return self._resolve(key) is not None

    def __getitem__(self, key: str) -> AgentProfile:
        resolved = self._resolve(key)
        if resolved is None:
            raise KeyError(key)
        return super().__getitem__(resolved)

    def get(self, key: str, default=None):
        resolved = self._resolve(key)
        if resolved is None:
            return default
        return super().__getitem__(resolved)

    def by_category(self, category: str) -> list[AgentProfile]:
        cat = category.strip().lower()
        return [p for p in self.values() if p.category.lower() == cat]

    def categories(self) -> dict[str, list[str]]:
        grouped: dict[str, list[str]] = {}
        for p in self.values():
            grouped.setdefault(p.category or "core", []).append(p.name)
        return grouped

    def catalog(self, category: str | None = None) -> list[dict[str, str]]:
        """Return lightweight metadata-only catalog (never reads disk bodies)."""
        items = self.by_category(category) if category else list(self.values())
        return [
            {
                "name": p.name,
                "title": p.title,
                "category": p.category or "core",
                "description": p.description,
            }
            for p in items
        ]

    def search(self, query: str, limit: int = 10) -> list[AgentProfile]:
        """Fast metadata-only search across agents (never triggers disk reads)."""
        terms = [t for t in re.split(r"[^a-z0-9]+", query.lower()) if len(t) >= 2]
        if not terms:
            return list(self.values())[:limit]
        scored: list[tuple[int, str, AgentProfile]] = []
        for p in self.values():
            score = 0
            name_l = p.name.lower()
            title_l = p.title.lower()
            cat_l = p.category.lower()
            desc_l = p.description.lower()
            vibe_l = p.vibe.lower()
            for t in terms:
                if t == name_l or t == cat_l:
                    score += 10
                elif t in name_l or t in title_l:
                    score += 6
                elif t in cat_l:
                    score += 4
                elif t in desc_l:
                    score += 3
                elif t in vibe_l:
                    score += 2
            if score > 0:
                scored.append((score, p.name, p))
        scored.sort(key=lambda item: (-item[0], item[1]))
        return [p for _, _, p in scored[:limit]]


def _parse_header_meta(head: str) -> dict[str, str]:
    """Parse frontmatter `key: value`, YAML scalar lists (e.g. `tools:`), and
    folded/literal multiline strings (`>`, `|`), while safely skipping complex
    nested YAML object blocks (e.g. `services:`).
    """
    meta: dict[str, str] = {}
    current_key: str | None = None
    multiline_mode: str = ""  # "", "list", "fold", "literal", "ignore"
    buffer: list[str] = []

    def _flush() -> None:
        nonlocal current_key, multiline_mode, buffer
        if current_key is not None and buffer:
            if multiline_mode == "list":
                meta[current_key] = ", ".join(buffer)
            elif multiline_mode == "fold":
                meta[current_key] = " ".join(buffer).strip()
            elif multiline_mode == "literal":
                meta[current_key] = "\n".join(buffer).strip()
        current_key = None
        multiline_mode = ""
        buffer = []

    for line in head.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue

        # Continuation / indented / YAML list item line
        if line[0] in (" ", "\t", "-"):
            if current_key is None or multiline_mode == "ignore":
                continue
            if multiline_mode in ("fold", "literal"):
                buffer.append(stripped)
            elif stripped.startswith("-"):
                item = stripped[1:].strip()
                # Nested mapping like `- name: Foo` -> ignore whole complex block
                if ":" in item and not (item.startswith(("'", '"')) and item.endswith(("'", '"'))):
                    multiline_mode = "ignore"
                    buffer.clear()
                elif item:
                    multiline_mode = "list"
                    buffer.append(_unquote(item))
            continue

        _flush()
        key, sep, value = line.partition(":")
        if not sep:
            raise ValueError(f"header line is not 'key: value': {stripped!r}")
        k = key.strip().lower()
        v = value.strip()

        if v in (">", ">-", ">+"):
            meta[k] = ""
            current_key = k
            multiline_mode = "fold"
            buffer = []
        elif v in ("|", "|-", "|+"):
            meta[k] = ""
            current_key = k
            multiline_mode = "literal"
            buffer = []
        elif not v:
            meta[k] = ""
            current_key = k
            multiline_mode = "list"
            buffer = []
        else:
            meta[k] = _unquote(v)

    _flush()
    return meta


def _build_profile(
    meta: dict[str, str],
    *,
    file: str = "",
    category: str = "",
    instructions_inline: str | None = None,
    source_path: Path | None = None,
    body_offset: int = 0,
    source_mtime_ns: int = 0,
    source_size: int = 0,
) -> AgentProfile:
    raw_name = meta.get("name", "").strip()
    if not raw_name:
        raise ValueError("name is missing")
    name = _slugify(raw_name)
    if not _NAME_RE.match(name):
        raise ValueError("name must be 2-64 lowercase letters, digits, - or _")

    has_tools_key = "tools" in meta
    tools = _normalize_tools(meta.get("tools", ""), has_tools_key)

    mode = meta.get("mode", "").lower()
    if mode not in MODES:
        raise ValueError(f"mode must be one of: {', '.join(m for m in MODES if m)}")

    def _int(key: str, default: int, lo: int, hi: int) -> int:
        raw_val = meta.get(key)
        if raw_val is None or raw_val == "":
            return default
        try:
            return max(lo, min(hi, int(raw_val)))
        except (TypeError, ValueError):
            raise ValueError(f"{key} must be a whole number") from None

    # Preserve original Display Name as title when `title:` is not explicitly set
    title = meta.get("title") or (raw_name if any(c.isupper() or c == " " for c in raw_name) else name.title())

    return AgentProfile(
        name=name,
        title=title,
        description=meta.get("description", ""),
        tools=tools,
        minutes=_int("minutes", 10, 1, 720),
        rounds=_int("rounds", 40, 1, 1000),
        instructions=instructions_inline if instructions_inline is not None else "",
        file=file,
        mode="" if mode == "agent" else mode,
        category=category or "core",
        color=meta.get("color", ""),
        emoji=meta.get("emoji", ""),
        vibe=meta.get("vibe", ""),
        _source_path=source_path,
        _body_offset=body_offset,
        _source_mtime_ns=source_mtime_ns,
        _source_size=source_size,
    )


def parse(text: str, file: str = "", category: str = "") -> AgentProfile:
    """Parse a full Markdown profile string into an eager `AgentProfile`.

    Raises ValueError with a readable reason.
    """
    text = text.lstrip("\ufeff")
    m = re.match(r"^---\s*\r?\n(.*?)\r?\n---\s*(?:\r?\n|$)(.*)$", text, re.S)
    if not m:
        raise ValueError("no header -- a profile starts with a --- block")
    head, body = m.group(1), m.group(2).strip()
    if not body:
        raise ValueError("no instructions under the header")
    meta = _parse_header_meta(head)
    return _build_profile(
        meta,
        file=file,
        category=category,
        instructions_inline=body,
    )


def parse_lazy(path: Path, rel_file: str = "", category: str = "") -> AgentProfile:
    """Read ONLY the frontmatter header from `path` and return a lazy `AgentProfile`.

    Never reads the Markdown instructions body into memory until accessed.
    """
    resolved = path.resolve()
    st = resolved.stat()
    header_chunks: list[bytes] = []
    total_bytes = 0
    body_offset = 0
    found_closing = False

    with resolved.open("rb") as fh:
        first = fh.readline()
        if first.startswith(b"\xef\xbb\xbf"):
            first = first[3:]
        if first.strip() != b"---":
            raise ValueError("no header -- a profile starts with a --- block")

        for _ in range(_MAX_HEADER_LINES):
            line = fh.readline()
            if not line:
                break
            if line.strip() == b"---":
                body_offset = fh.tell()
                found_closing = True
                break
            total_bytes += len(line)
            if total_bytes > _MAX_HEADER_BYTES:
                raise ValueError("header exceeds maximum allowed size")
            header_chunks.append(line)

        if not found_closing:
            raise ValueError("unclosed --- header block")

        # Fast non-empty body verification without reading the entire file
        sample = fh.read(256)
        while sample and not sample.strip():
            sample = fh.read(256)
        if not sample:
            raise ValueError("no instructions under the header")

    head_text = b"".join(header_chunks).decode("utf-8", errors="replace")
    meta = _parse_header_meta(head_text)
    return _build_profile(
        meta,
        file=rel_file or path.name,
        category=category,
        instructions_inline=None,
        source_path=resolved,
        body_offset=body_offset,
        source_mtime_ns=st.st_mtime_ns,
        source_size=st.st_size,
    )


def _iter_profile_files(root: Path) -> list[tuple[Path, str, str]]:
    """Fast context-managed `os.scandir` recursive discovery of `.md` profiles.

    Skips directories/files starting with `_` or `.` and skips `README.md`.
    Returns subfolder profiles first, then root-level profiles so core root
    agents (`general.md`, `researcher.md`) keep override priority within a dir.
    """
    sub_items: list[tuple[Path, str, str]] = []
    root_items: list[tuple[Path, str, str]] = []

    def _walk(curr: Path, rel_parts: tuple[str, ...]) -> None:
        try:
            with os.scandir(curr) as it:
                entries = sorted(it, key=lambda e: e.name.lower())
        except OSError:
            return
        for entry in entries:
            name = entry.name
            if name.startswith(("_", ".")):
                continue
            if entry.is_dir(follow_symlinks=False):
                _walk(Path(entry.path), rel_parts + (name,))
            elif entry.is_file(follow_symlinks=False):
                low = name.lower()
                if not low.endswith(".md") or low == "readme.md":
                    continue
                rel = "/".join(rel_parts + (name,)) if rel_parts else name
                cat = rel_parts[0] if rel_parts else "core"
                target = sub_items if rel_parts else root_items
                target.append((Path(entry.path), rel, cat))

    _walk(root, ())
    return sub_items + root_items


def load(dirs, log=print) -> AgentRegistry:
    """Lazily load every valid profile in `dirs` (including category subfolders).

    A later directory's profile replaces an earlier one of the same name, so a
    user folder can override a shipped one. Only frontmatter headers are read
    during `load()`; instruction bodies load on-demand with a bounded LRU cache.
    """
    out = AgentRegistry()
    for d in dirs:
        d = Path(d)
        if not d.is_dir():
            continue
        for path, rel_file, category in _iter_profile_files(d):
            try:
                prof = parse_lazy(path, rel_file=rel_file, category=category)
            except Exception as e:
                log(f"[Tasks] agent profile {rel_file} skipped -- {e}")
                continue
            out.register(prof, stem=path.stem)
    if not out:
        out.register(FALLBACK)
    return out

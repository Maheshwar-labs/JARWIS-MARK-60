"""core/tasks/router.py — Hybrid Multi-Agent Router for 50–1,000+ Markdown Agent Profiles.

Architecture (grounded in Anthropic's Routing + Progressive Disclosure patterns and
Hybrid BM25F + Reciprocal Rank Fusion retrieval):
  1. Field-Weighted BM25F over every loaded `agents/*.md` profile:
       name (4.0x) > title (3.0x) > description (2.0x) > instructions excerpt (0.6x)
     Single canonical token per word (no double-counting) — runs in < 1 ms, ~0 MB RAM.
  2. Multi-Term / Name-Title Anchor Confidence Gate:
     Prevents single accidental homonyms (e.g. "train trip" vs "AI training datasets")
     from misrouting everyday generic tasks away from `general`.
  3. English + Hinglish Domain Synonym Expansion (query-side only, never pollutes doc IDF).
  4. Optional RAM-Aware FastEmbed ONNX Dense Channel (`BAAI/bge-small-en-v1.5`) with
     SHA-256 SSD cache (`memory/tasks/agent_router_vectors.npz`) fused via Reciprocal Rank
     Fusion (RRF). Lazy-loaded only when >= 1.4 GB RAM is free and `semantic-router` is
     installed — zero boot lag, zero crash risk on 8 GB RAM laptops.
"""
from __future__ import annotations

import hashlib
import math
import os
import re
import threading
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

_MODEL_NAME = "BAAI/bge-small-en-v1.5"
_DEFAULT_CACHE = Path(__file__).resolve().parent.parent.parent / "memory" / "tasks" / "agent_router_vectors.npz"

_STOPWORDS = frozenset({
    "a", "about", "all", "an", "and", "are", "as", "at", "be", "best", "build", "by",
    "can", "check", "checklist", "create", "day", "do", "fast", "find", "for", "from",
    "get", "give", "good", "help", "how", "i", "in", "into", "is", "it", "item", "items",
    "just", "list", "lists", "make", "me", "my", "need", "new", "now", "of", "on", "open",
    "or", "organize", "our", "plan", "please", "prepare", "quick", "run", "shopping",
    "show", "simple", "some", "task", "tell", "that", "the", "thing", "things", "this",
    "to", "today", "tomorrow", "trip", "up", "us", "use", "want", "we", "weekend", "with",
    "work", "write", "you", "your",
    # Hinglish filler words
    "jarvis", "karo", "kar", "karna", "hai", "hain", "ka", "ki", "ke", "ko", "se",
    "mein", "mera", "meri", "mere", "ek", "aur", "banao", "bana", "de",
})

# Keep short domain acronyms un-stemmed and searchable
_KEEP_SHORT = frozenset({
    "ui", "ux", "ai", "ml", "qa", "pr", "ci", "cd", "db", "ip", "os", "pm", "dx",
    "fp", "seo", "aeo", "ppc", "ats", "cms", "api", "sql", "xss", "iam", "aws",
    "gcp", "tax", "gst", "itr", "roi", "kpi", "okr", "prd", "mom", "cpc", "ctr",
    "roas", "cv", "ab", "3d",
})

# Query-side English + Hinglish domain synonym expansion (applied only to queries)
_QUERY_SYNONYMS: dict[str, tuple[str, ...]] = {
    "pentest": ("penetration", "tester", "security", "vulnerability"),
    "pentesting": ("penetration", "tester", "security", "vulnerability"),
    "hack": ("penetration", "security", "vulnerability", "audit"),
    "hacking": ("penetration", "security", "vulnerability", "audit"),
    "exploit": ("penetration", "tester", "security", "vulnerability"),
    "owasp": ("application", "security", "penetration", "engineer"),
    "sqli": ("application", "security", "penetration", "code"),
    "sql": ("application", "security", "injection", "backend"),
    "injection": ("application", "security", "auditor"),
    "xss": ("application", "security", "penetration", "code"),
    "vuln": ("vulnerability", "security", "penetration", "auditor"),
    "secret": ("secrets", "credential", "hygiene", "security"),
    "secrets": ("secrets", "credential", "hygiene", "security"),
    "apikey": ("secrets", "credential", "hygiene"),
    "credentials": ("secrets", "credential", "hygiene"),
    "leak": ("secrets", "credential", "hygiene", "incident"),
    "breach": ("incident", "responder", "secops", "security"),
    "ransomware": ("incident", "responder", "secops", "security"),
    "malware": ("incident", "responder", "secops", "security"),
    "soc": ("secops", "incident", "responder", "security"),
    "gdpr": ("compliance", "auditor", "security"),
    "hipaa": ("compliance", "auditor", "security"),
    "soc2": ("compliance", "auditor", "security"),
    "iso27001": ("compliance", "auditor", "security"),
    "solidity": ("blockchain", "security", "auditor"),
    "web3": ("blockchain", "security", "auditor"),
    "smartcontract": ("blockchain", "security", "auditor"),
    "aws": ("cloud", "security", "architect"),
    "azure": ("cloud", "security", "architect"),
    "gcp": ("cloud", "security", "architect"),
    "iam": ("cloud", "security", "architect"),
    "paisa": ("financial", "analyst", "bookkeeper", "budget"),
    "budget": ("fp", "financial", "analyst", "bookkeeper"),
    "cashflow": ("fp", "financial", "bookkeeper", "controller"),
    "accounting": ("bookkeeper", "controller", "financial"),
    "bookkeeping": ("bookkeeper", "controller", "financial"),
    "ledger": ("bookkeeper", "controller"),
    "pnl": ("fp", "financial", "analyst", "controller"),
    "forecast": ("fp", "financial", "analyst"),
    "valuation": ("investment", "researcher", "financial", "analyst"),
    "stocks": ("investment", "researcher", "financial"),
    "stock": ("investment", "researcher", "financial"),
    "portfolio": ("investment", "researcher", "financial"),
    "equity": ("investment", "researcher", "financial"),
    "tax": ("tax", "strategist", "financial"),
    "gst": ("tax", "strategist", "financial"),
    "itr": ("tax", "strategist", "financial"),
    "wireframe": ("ux", "ui", "architect", "designer"),
    "mockup": ("ui", "designer", "visual"),
    "figma": ("ui", "ux", "designer"),
    "interface": ("ui", "ux", "designer", "architect"),
    "usability": ("ux", "researcher", "architect"),
    "accessibility": ("inclusive", "visuals", "ux", "ui"),
    "delight": ("whimsy", "injector", "ux", "ui"),
    "microinteraction": ("whimsy", "injector", "ui"),
    "logo": ("brand", "guardian", "visual"),
    "branding": ("brand", "guardian", "visual"),
    "midjourney": ("image", "prompt", "engineer"),
    "dalle": ("image", "prompt", "engineer"),
    "flux": ("image", "prompt", "engineer"),
    "resume": ("ats", "validator", "architect"),
    "cv": ("ats", "validator", "architect"),
    "seo": ("aeo", "search", "optimizer", "baidu", "agentic"),
    "keywords": ("search", "query", "analyst", "seo"),
    "aso": ("app", "store", "optimizer"),
    "ads": ("paid", "ppc", "campaign", "ad", "creative", "social"),
    "googleads": ("ppc", "campaign", "strategist", "paid"),
    "metaads": ("paid", "social", "strategist", "ad"),
    "facebookads": ("paid", "social", "strategist", "ad"),
    "displayads": ("programmatic", "display", "buyer"),
    "analytics": ("tracking", "measurement", "statistician"),
    "ga4": ("tracking", "measurement", "specialist"),
    "pixel": ("tracking", "measurement", "specialist"),
    "carousel": ("carousel", "growth", "engine"),
    "linkedin": ("carousel", "growth", "content"),
    "instagram": ("carousel", "growth", "paid", "social"),
    "book": ("book", "co", "author", "narratologist"),
    "novel": ("narratologist", "book", "author", "storyteller"),
    "story": ("narratologist", "visual", "storyteller"),
    "plot": ("narratologist", "storyteller"),
    "history": ("historian",),
    "historical": ("historian",),
    "culture": ("anthropologist",),
    "ethnography": ("anthropologist",),
    "geography": ("geographer",),
    "map": ("geographer",),
    "psychology": ("psychologist", "behavioral", "nudge"),
    "habit": ("behavioral", "nudge", "psychologist"),
    "nudge": ("behavioral", "nudge", "engine"),
    "statistics": ("statistician", "experiment"),
    "stats": ("statistician", "experiment"),
    "regression": ("statistician",),
    "hypothesis": ("statistician", "experiment", "tracker"),
    "abtest": ("experiment", "tracker", "statistician"),
    "sprint": ("sprint", "prioritizer", "project", "jira"),
    "backlog": ("sprint", "prioritizer", "product", "manager"),
    "roadmap": ("product", "manager", "sprint"),
    "prd": ("product", "manager"),
    "jira": ("jira", "workflow", "steward"),
    "meeting": ("meeting", "notes", "specialist"),
    "minutes": ("meeting", "notes", "specialist"),
    "transcript": ("meeting", "notes", "specialist"),
    "trends": ("trend", "researcher"),
    "feedback": ("feedback", "synthesizer", "ux"),
    "onboarding": ("codebase", "onboarding", "engineer"),
    "pr": ("code", "reviewer"),
    "pull": ("code", "reviewer"),
    "quality": ("code", "reviewer"),
    "refactor": ("code", "reviewer", "backend", "architect"),
    "microservice": ("backend", "architect", "api", "platform"),
    "database": ("backend", "architect", "data"),
    "wordpress": ("cms", "developer"),
    "cms": ("cms", "developer"),
    "llm": ("ai", "engineer", "agentic"),
    "rag": ("ai", "engineer", "data"),
    "china": ("china", "baidu", "bilibili"),
    "wechat": ("china", "commerce", "localization"),
    "tmall": ("china", "commerce", "operator"),
    "bilibili": ("bilibili", "content", "strategist"),
    "baidu": ("baidu", "seo", "specialist"),
    "research": ("researcher", "research", "synthesist"),
    "compare": ("researcher", "research", "synthesist"),
    "sources": ("researcher", "research", "synthesist"),
    "citations": ("researcher", "ai", "citation"),
}

_RESEARCH_CUES = frozenset({
    "research", "investigate", "sources", "citations", "cited", "literature",
    "survey", "deep", "comprehensive", "compare", "comparison", "report",
})


@dataclass
class RouteMatch:
    name: str
    score: float
    bm25_score: float
    semantic_score: float
    matched_terms: list[str]
    name_title_hits: int = 0
    distinct_hits: int = 0


@dataclass
class RouteDecision:
    profile: Any
    requested: str
    mode: str           # explicit | fuzzy | auto | upgraded | research_fallback | general_fallback
    confidence: float
    reason: str
    candidates: list[RouteMatch]


def _stem(tok: str) -> str:
    """Lightweight deterministic suffix stemmer preserving short domain acronyms."""
    if len(tok) <= 3 or tok in _KEEP_SHORT:
        return tok
    for suf, rep in (
        ("ies", "y"),
        ("ating", "at"),
        ("izing", "iz"),
        ("ising", "is"),
        ("ment", ""),
        ("tion", ""),
        ("sion", ""),
        ("ness", ""),
        ("ers", ""),
        ("ing", ""),
        ("ist", ""),
        ("ian", ""),
        ("or", ""),
        ("er", ""),
        ("ed", ""),
    ):
        if tok.endswith(suf) and len(tok) - len(suf) >= 3:
            return tok[: -len(suf)] + rep
    if tok.endswith("s") and not tok.endswith("ss") and len(tok) > 4:
        return tok[:-1]
    return tok


def tokenize(text: str, expand_synonyms: bool = False) -> list[str]:
    """Emit one canonical stemmed token per meaningful word (plus optional query synonyms)."""
    if not text:
        return []
    spaced = re.sub(r"([a-z])([A-Z])", r"\1 \2", str(text))
    spaced = spaced.replace("FP&A", "fp fpa").replace("fp&a", "fp fpa").replace("A/B", "abtest")
    raw = re.findall(r"[a-zA-Z0-9]+", spaced.lower())
    out: list[str] = []
    for tok in raw:
        if tok in _STOPWORDS:
            continue
        if len(tok) < 2:
            continue
        if len(tok) == 2 and tok not in _KEEP_SHORT:
            continue
        st = _stem(tok)
        out.append(st)
        if expand_synonyms:
            for syn in _QUERY_SYNONYMS.get(tok, ()) or _QUERY_SYNONYMS.get(st, ()):
                out.append(_stem(syn))
    return out


def _normalize_slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(text or "").strip().lower()).strip("-")


class _OptionalSemantic:
    """Lazy, RAM-aware FastEmbed ONNX scorer with SHA-256 SSD cache. Never fails."""

    MIN_FREE_RAM_GB = 1.4

    def __init__(self, cache_path: Path = _DEFAULT_CACHE, model_name: str = _MODEL_NAME) -> None:
        self.cache_path = cache_path
        self.model_name = model_name
        self._lock = threading.RLock()
        self._encoder = None
        self._names: list[str] = []
        self._matrix = None
        self._fingerprint = ""
        self._attempted = False
        self.status = "idle"

    def _has_ram_headroom(self) -> bool:
        try:
            import psutil
            free_gb = psutil.virtual_memory().available / (1024 ** 3)
            return free_gb >= self.MIN_FREE_RAM_GB
        except Exception:
            return True

    def ensure_ready(self, docs: dict[str, str], encoder_override=None, force: bool = False) -> bool:
        if not docs:
            return False
        names = sorted(docs.keys())
        h = hashlib.sha256()
        h.update(self.model_name.encode("utf-8"))
        for n in names:
            h.update(n.encode("utf-8"))
            h.update(b"\0")
            h.update(docs[n].encode("utf-8"))
            h.update(b"\n")
        fp = h.hexdigest()

        with self._lock:
            if self._matrix is not None and self._fingerprint == fp:
                return True
            if self._attempted and not force and self._fingerprint == fp:
                return False

        if not force and encoder_override is None and not self._has_ram_headroom():
            self.status = "skipped_low_ram"
            return False

        try:
            import numpy as np
        except Exception:
            self.status = "unavailable"
            return False

        def _norm(mat):
            arr = np.asarray(mat, dtype=np.float32)
            if arr.ndim == 1:
                nrm = float(np.linalg.norm(arr))
                return arr / (nrm if nrm > 1e-9 else 1.0)
            nrms = np.linalg.norm(arr, axis=1, keepdims=True)
            return arr / np.where(nrms > 1e-9, nrms, 1.0)

        if self.cache_path.exists():
            try:
                data = np.load(self.cache_path, allow_pickle=False)
                if str(data["fingerprint"].item()) == fp:
                    c_names = [str(x) for x in data["names"].tolist()]
                    c_mat = np.asarray(data["vectors"], dtype=np.float32)
                    if len(c_names) == len(names) and c_mat.shape[0] == len(names):
                        with self._lock:
                            if encoder_override is not None:
                                self._encoder = encoder_override
                            self._names = c_names
                            self._matrix = c_mat
                            self._fingerprint = fp
                            self._attempted = True
                            self.status = "ready (ssd_cache)"
                        return True
            except Exception:
                pass

        try:
            if encoder_override is not None:
                enc = encoder_override
            else:
                from semantic_router.encoders import FastEmbedEncoder
                enc = FastEmbedEncoder(name=self.model_name)
            vecs = enc([docs[n] for n in names])
            mat = _norm(vecs)
            self.cache_path.parent.mkdir(parents=True, exist_ok=True)
            np.savez_compressed(
                self.cache_path,
                fingerprint=np.array(fp),
                names=np.array(names, dtype=str),
                vectors=mat,
            )
            with self._lock:
                self._encoder = enc
                self._names = names
                self._matrix = mat
                self._fingerprint = fp
                self._attempted = True
                self.status = "ready (fresh_embed)"
            return True
        except Exception as exc:
            with self._lock:
                self._attempted = True
                self._fingerprint = fp
                self.status = f"bm25_only ({type(exc).__name__})"
            return False

    def score(self, query: str) -> dict[str, float]:
        with self._lock:
            if self._matrix is None or not self._names:
                return {}
            names = self._names
            mat = self._matrix
            enc = self._encoder
        try:
            import numpy as np
            if enc is None:
                from semantic_router.encoders import FastEmbedEncoder
                enc = FastEmbedEncoder(name=self.model_name)
                with self._lock:
                    self._encoder = enc
            qv = np.asarray(enc([query])[0], dtype=np.float32)
            nrm = float(np.linalg.norm(qv))
            qv = qv / (nrm if nrm > 1e-9 else 1.0)
            sims = mat @ qv
            return {n: max(0.0, float(s)) for n, s in zip(names, sims)}
        except Exception:
            return {}


class AgentRouter:
    """Field-Weighted BM25F + Multi-Term Evidence Gate + Optional FastEmbed RRF Router."""

    AUTO_MIN_BM25 = 2.4
    STRICT_UPGRADE_BM25 = 4.6
    FUZZY_MIN_BM25 = 1.5
    RRF_K = 60.0

    def __init__(
        self,
        profiles: dict[str, Any],
        cache_path: Path = _DEFAULT_CACHE,
        enable_semantic: bool = True,
        encoder_override=None,
    ) -> None:
        self._lock = threading.RLock()
        self._profiles: dict[str, Any] = {}
        self._slug_map: dict[str, str] = {}
        self._name_title_tokens: dict[str, set[str]] = {}
        self._field_tf: dict[str, Counter] = {}
        self._doc_len: dict[str, float] = {}
        self._df: Counter = Counter()
        self._avgdl: float = 1.0
        self._docs: dict[str, str] = {}
        self._enable_semantic = enable_semantic
        self._encoder_override = encoder_override
        self._semantic = _OptionalSemantic(cache_path=cache_path)
        self.rebuild(profiles)

    def rebuild(self, profiles: dict[str, Any]) -> None:
        slug_map: dict[str, str] = {}
        nt_tokens: dict[str, set[str]] = {}
        field_tf: dict[str, Counter] = {}
        doc_len: dict[str, float] = {}
        df: Counter = Counter()
        docs: dict[str, str] = {}

        for name, prof in profiles.items():
            low = name.lower()
            title = getattr(prof, "title", "") or ""
            desc = getattr(prof, "description", "") or ""
            instr = (getattr(prof, "instructions", "") or "")[:650]

            slug_map[_normalize_slug(low)] = name
            slug_map[_normalize_slug(title)] = name

            name_toks = set(tokenize(name.replace("-", " ").replace("_", " "), expand_synonyms=False))
            title_toks = set(tokenize(title, expand_synonyms=False))
            nt_tokens[name] = name_toks | title_toks

            w_tf: Counter = Counter()
            for toks, weight in (
                (name_toks, 4.0),
                (title_toks, 3.0),
                (set(tokenize(desc, expand_synonyms=False)), 2.0),
                (set(tokenize(instr, expand_synonyms=False)), 0.6),
            ):
                for tok in toks:
                    w_tf[tok] += weight

            field_tf[name] = w_tf
            doc_len[name] = max(1.0, sum(w_tf.values()))
            for tok in w_tf:
                df[tok] += 1

            docs[name] = f"{name.replace('-', ' ')} — {title}: {desc} {instr[:240]}".strip()

        avgdl = (sum(doc_len.values()) / len(doc_len)) if doc_len else 1.0
        with self._lock:
            self._profiles = dict(profiles)
            self._slug_map = slug_map
            self._name_title_tokens = nt_tokens
            self._field_tf = field_tf
            self._doc_len = doc_len
            self._df = df
            self._avgdl = avgdl
            self._docs = docs

    def search(
        self,
        query: str,
        top_k: int = 5,
        include_general: bool = False,
        use_semantic: bool | None = None,
    ) -> list[RouteMatch]:
        q_unique = list(dict.fromkeys(tokenize(query, expand_synonyms=True)))
        q_slug = _normalize_slug(query)

        want_sem = self._enable_semantic if use_semantic is None else use_semantic
        sem_scores: dict[str, float] = {}
        if want_sem:
            with self._lock:
                docs_snap = dict(self._docs)
            if self._semantic.ensure_ready(
                docs_snap,
                encoder_override=self._encoder_override,
                force=(self._encoder_override is not None),
            ):
                sem_scores = self._semantic.score(query)

        with self._lock:
            N = max(1, len(self._profiles))
            k1, b = 1.4, 0.7
            bm25_raw: dict[str, float] = {}
            matched_map: dict[str, list[str]] = {}
            nt_hit_map: dict[str, int] = {}

            for name in self._profiles:
                if not include_general and name == "general":
                    continue
                tf = self._field_tf[name]
                dl = self._doc_len[name]
                nt_set = self._name_title_tokens[name]
                score = 0.0
                hits: list[str] = []
                nt_hits = 0
                for term in q_unique:
                    f = tf.get(term, 0.0)
                    if f > 0:
                        n_qi = self._df.get(term, 0)
                        idf = math.log(1.0 + (N - n_qi + 0.5) / (n_qi + 0.5))
                        score += idf * (f * (k1 + 1.0)) / (f + k1 * (1.0 - b + b * dl / self._avgdl))
                        hits.append(term)
                        if term in nt_set:
                            nt_hits += 1

                name_slug = _normalize_slug(name)
                if name_slug and len(name_slug) >= 4 and name_slug in q_slug:
                    score += 8.0
                    nt_hits += 2
                    hits.insert(0, name)

                bm25_raw[name] = score
                matched_map[name] = hits[:6]
                nt_hit_map[name] = nt_hits

            bm25_ranked = sorted(bm25_raw.keys(), key=lambda n: bm25_raw[n], reverse=True)
            bm25_pos = {n: idx + 1 for idx, n in enumerate(bm25_ranked)}
            max_bm25 = max(bm25_raw.values(), default=0.0)

            use_hybrid = bool(sem_scores)
            sem_pos: dict[str, int] = {}
            if use_hybrid:
                sem_ranked = sorted(bm25_raw.keys(), key=lambda n: sem_scores.get(n, 0.0), reverse=True)
                sem_pos = {n: idx + 1 for idx, n in enumerate(sem_ranked)}

            combined: list[RouteMatch] = []
            for name in bm25_raw:
                bm = bm25_raw[name]
                sm = sem_scores.get(name, 0.0)
                if use_hybrid:
                    rrf = (0.58 / (self.RRF_K + bm25_pos[name])) + (0.42 / (self.RRF_K + sem_pos[name]))
                    bm_norm = (bm / max_bm25) if max_bm25 > 1e-9 else 0.0
                    final = (rrf * 60.0) * 0.5 + (0.60 * bm_norm + 0.40 * sm) * 0.5
                else:
                    final = bm
                if bm > 0.0 or sm > 0.35:
                    combined.append(RouteMatch(
                        name=name,
                        score=round(final, 4),
                        bm25_score=round(bm, 3),
                        semantic_score=round(sm, 3),
                        matched_terms=matched_map[name],
                        name_title_hits=nt_hit_map[name],
                        distinct_hits=len(matched_map[name]),
                    ))

            combined.sort(key=lambda m: (m.score, m.bm25_score), reverse=True)
            return combined[: max(1, int(top_k))]

    @staticmethod
    def _has_solid_evidence(m: RouteMatch, min_bm25: float) -> bool:
        """Require either a name/title anchor OR >= 2 distinct domain hits (stops stray homonyms)."""
        if m.name_title_hits >= 1 and m.bm25_score >= min_bm25:
            return True
        if m.distinct_hits >= 2 and m.bm25_score >= min_bm25 * 1.25:
            return True
        if m.semantic_score >= 0.65 and m.distinct_hits >= 1:
            return True
        return False

    def route(self, task: str, requested_agent: str = "auto") -> RouteDecision:
        req = str(requested_agent or "").strip().lower()
        profiles = self._profiles
        fallback_prof = profiles.get("general") or next(iter(profiles.values()))

        # 1. Exact specialist name
        if req and req not in ("auto", "general"):
            if req in profiles:
                return RouteDecision(
                    profile=profiles[req],
                    requested=req,
                    mode="explicit",
                    confidence=1.0,
                    reason=f"exact specialist requested: {req}",
                    candidates=[RouteMatch(req, 1.0, 10.0, 1.0, [req], 2, 1)],
                )
            # 2. Normalized slug / title match ("ui designer" -> "ui-designer")
            norm_req = _normalize_slug(req)
            if norm_req in self._slug_map:
                hit_name = self._slug_map[norm_req]
                return RouteDecision(
                    profile=profiles[hit_name],
                    requested=req,
                    mode="fuzzy",
                    confidence=0.96,
                    reason=f"normalized '{req}' -> '{hit_name}'",
                    candidates=[RouteMatch(hit_name, 0.96, 9.0, 0.96, [hit_name], 2, 1)],
                )
            # 3. Fuzzy search combining hint (2x) + task
            hits = self.search(f"{req} {req} {task}", top_k=4, include_general=False)
            if hits and self._has_solid_evidence(hits[0], self.FUZZY_MIN_BM25):
                best = hits[0]
                return RouteDecision(
                    profile=profiles[best.name],
                    requested=req,
                    mode="fuzzy",
                    confidence=round(min(0.95, max(best.semantic_score, best.bm25_score / 10.0)), 2),
                    reason=f"fuzzy matched '{req}' -> '{best.name}' ({', '.join(best.matched_terms[:4])})",
                    candidates=hits,
                )

        # 4. Auto-route (`""` or `"auto"`) OR strict upgrade from `"general"`
        hits = self.search(task, top_k=5, include_general=False)
        top = hits[0] if hits else None
        second = hits[1] if len(hits) > 1 else None

        if req == "general":
            margin = (top.bm25_score - second.bm25_score) if (top and second) else (top.bm25_score if top else 0.0)
            if top and top.name != "researcher" and top.name_title_hits >= 1 and (
                top.bm25_score >= self.STRICT_UPGRADE_BM25
                or (top.bm25_score >= 3.5 and margin >= 1.4 and top.distinct_hits >= 2)
            ):
                conf = round(min(0.96, max(top.semantic_score, top.bm25_score / 9.0)), 2)
                return RouteDecision(
                    profile=profiles[top.name],
                    requested=req,
                    mode="upgraded",
                    confidence=conf,
                    reason=f"auto-upgraded from general -> '{top.name}' (matched: {', '.join(top.matched_terms[:4])})",
                    candidates=hits,
                )
            return RouteDecision(
                profile=fallback_prof,
                requested=req,
                mode="general_fallback",
                confidence=0.75,
                reason="general assistant retained for everyday/broad task",
                candidates=hits,
            )

        # Standard auto mode (`""` or `"auto"`)
        if top and self._has_solid_evidence(top, self.AUTO_MIN_BM25):
            conf = round(min(0.98, max(top.semantic_score, top.bm25_score / 8.5)), 2)
            return RouteDecision(
                profile=profiles[top.name],
                requested=req or "auto",
                mode="auto",
                confidence=conf,
                reason=f"matched: {', '.join(top.matched_terms[:4]) or 'semantic intent'}",
                candidates=hits,
            )

        raw_words = set(re.findall(r"[a-z]+", str(task or "").lower()))
        if "researcher" in profiles and (raw_words & _RESEARCH_CUES):
            return RouteDecision(
                profile=profiles["researcher"],
                requested=req or "auto",
                mode="research_fallback",
                confidence=0.78,
                reason="research intent detected -> researcher",
                candidates=hits,
            )

        return RouteDecision(
            profile=fallback_prof,
            requested=req or "auto",
            mode="general_fallback",
            confidence=0.65,
            reason="no narrow specialist cleared evidence gate -> general",
            candidates=hits,
        )

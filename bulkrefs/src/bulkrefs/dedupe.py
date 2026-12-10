"""Two-stage deduplication: exact DOI, then normalized title + year + first author (fuzzy)."""
from __future__ import annotations

from dataclasses import dataclass, field

from .models import Record
from .normalize import first_author_surname, normalize_title

try:
    from rapidfuzz import fuzz

    def _sim(a: str, b: str) -> float:
        return float(fuzz.ratio(a, b))
except ImportError:  # pragma: no cover - fallback keeps the tool usable
    from difflib import SequenceMatcher

    def _sim(a: str, b: str) -> float:
        return 100.0 * SequenceMatcher(None, a, b).ratio()


@dataclass
class DedupConfig:
    title_threshold: float = 93.0  # similarity (0-100) when a first author matches
    title_threshold_no_author: float = 97.0
    year_tolerance: int = 1  # online-first vs issue year
    min_title_chars: int = 20  # shorter titles only match exactly
    respect_doi_conflict: bool = True  # two different DOIs => treat as distinct records


@dataclass
class Cluster:
    cluster_id: int
    members: list[Record]
    methods: list[str]  # "doi" / "title_exact" / "title_fuzzy" per merge
    min_score: float = 100.0

    @property
    def primary_source(self) -> str:
        return self.members[0].source_db


@dataclass
class DedupResult:
    unique: list[Record]
    clusters: list[Cluster]
    total_in: int

    @property
    def duplicates_removed(self) -> int:
        return self.total_in - len(self.unique)


class _UF:
    def __init__(self, n):
        self.p = list(range(n))

    def find(self, x):
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]
            x = self.p[x]
        return x

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.p[max(ra, rb)] = min(ra, rb)
            return True
        return False


def _fuzzy_match(a: Record, b: Record, ta: str, tb: str, cfg: DedupConfig) -> tuple[str, float] | None:
    if a.year and b.year and abs(a.year - b.year) > cfg.year_tolerance:
        return None
    if cfg.respect_doi_conflict and a.doi and b.doi and a.doi != b.doi:
        return None
    if ta == tb and ta:
        return ("title_exact", 100.0) if len(ta) >= cfg.min_title_chars or _author_ok(a, b) else None
    if len(ta) < cfg.min_title_chars or len(tb) < cfg.min_title_chars:
        return None
    s = _sim(ta, tb)
    authors_known = bool(first_author_surname(a.authors) and first_author_surname(b.authors))
    need = cfg.title_threshold if authors_known else cfg.title_threshold_no_author
    return ("title_fuzzy", s) if s >= need else None


def _author_ok(a: Record, b: Record) -> bool:
    return bool(first_author_surname(a.authors)) and first_author_surname(a.authors) == first_author_surname(b.authors)


def deduplicate(records: list[Record], cfg: DedupConfig | None = None) -> DedupResult:
    cfg = cfg or DedupConfig()
    # Stable priority order: input file order, then row order.
    records = sorted(records, key=lambda r: (r.input_index, r.row))
    n = len(records)
    uf = _UF(n)
    methods: dict[int, list[tuple[str, float]]] = {}  # keyed by the record index that merged

    def note(i, method, score):
        methods.setdefault(i, []).append((method, score))

    # Stage 1: exact DOI
    by_doi: dict[str, int] = {}
    for i, r in enumerate(records):
        if r.doi:
            if r.doi in by_doi:
                j = by_doi[r.doi]
                if uf.union(j, i):
                    note(i, "doi", 100.0)
            else:
                by_doi[r.doi] = i
    doi_by_group = {uf.find(i): doi for doi, i in by_doi.items()}

    # Stage 2: fuzzy title within first-author blocks (+ authorless records vs same-year)
    titles = [normalize_title(r.title) for r in records]
    blocks: dict[str, list[int]] = {}
    for i, r in enumerate(records):
        blocks.setdefault(first_author_surname(r.authors), []).append(i)
    def candidate_pairs():
        """Lazily yield index pairs; blocks are sorted by year so we can stop early."""
        def yr(i):
            return records[i].year if records[i].year is not None else -1

        for key, idxs in blocks.items():
            if key == "":
                continue
            idxs = sorted(idxs, key=yr)
            for x, i in enumerate(idxs):
                for j in idxs[x + 1:]:
                    if yr(i) >= 0 and yr(j) - yr(i) > cfg.year_tolerance:
                        break
                    yield i, j
        by_year = sorted(range(n), key=yr)
        for i in blocks.get("", []):  # no author: compare with records of a similar year
            for j in by_year:
                if j != i and (yr(i) < 0 or yr(j) < 0 or abs(yr(i) - yr(j)) <= cfg.year_tolerance):
                    yield (min(i, j), max(i, j))

    for i, j in candidate_pairs():
        left, right = uf.find(i), uf.find(j)
        if left == right:
            continue
        left_doi, right_doi = doi_by_group.get(left), doi_by_group.get(right)
        if cfg.respect_doi_conflict and left_doi and right_doi and left_doi != right_doi:
            continue
        res = _fuzzy_match(records[i], records[j], titles[i], titles[j], cfg)
        if res and uf.union(i, j):
            note(i, res[0], res[1])
            if left_doi or right_doi:
                doi_by_group[uf.find(i)] = left_doi or right_doi

    groups: dict[int, list[int]] = {}
    for i in range(n):
        groups.setdefault(uf.find(i), []).append(i)

    unique, clusters = [], []
    for root in sorted(groups):
        idxs = sorted(groups[root])
        members = [records[i] for i in idxs]
        # content primary = most complete; attribution (source/priority) = earliest member
        best = max(members, key=lambda m: (m.completeness(), -m.input_index, -m.row))
        merged = _merge(best, members)
        unique.append(merged)
        if len(members) > 1:
            ms = [m for i in idxs for m in methods.get(i, [])]
            seen = list(dict.fromkeys(m for m, _ in ms)) or ["merged"]
            clusters.append(Cluster(len(clusters) + 1, members, seen,
                                    min((s for _, s in ms), default=100.0)))
    return DedupResult(unique, clusters, n)


def _merge(best: Record, members: list[Record]) -> Record:
    import copy

    out = copy.copy(best)
    out.authors = list(best.authors)
    out.keywords = list(best.keywords)
    for m in members:
        for f in ("abstract", "doi", "journal", "volume", "issue", "start_page", "end_page",
                  "url", "language", "doc_type", "accession"):
            if not getattr(out, f) and getattr(m, f):
                setattr(out, f, getattr(m, f))
        if not out.year and m.year:
            out.year = m.year
        if not out.authors and m.authors:
            out.authors = list(m.authors)
        for k in m.keywords:
            if k.casefold() not in {x.casefold() for x in out.keywords}:
                out.keywords.append(k)
    out.sources = list(dict.fromkeys(m.source_db for m in members))
    out.source_db = members[0].source_db  # earliest input = attributed source
    out.input_index, out.row = members[0].input_index, members[0].row
    return out

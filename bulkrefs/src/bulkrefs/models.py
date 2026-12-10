"""Normalized bibliographic record shared by all readers and the writer."""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Record:
    title: str = ""
    abstract: str = ""
    authors: list[str] = field(default_factory=list)  # "Last, First" where possible
    year: int | None = None
    doi: str = ""  # normalized: lowercase, no URL prefix
    journal: str = ""  # journal or proceedings / container title
    volume: str = ""
    issue: str = ""
    start_page: str = ""
    end_page: str = ""
    keywords: list[str] = field(default_factory=list)
    doc_type: str = ""  # free text from the source, e.g. "Conference paper"
    language: str = ""
    url: str = ""
    accession: str = ""  # EID / WoS UT / PMID / OpenAlex id
    source_db: str = ""  # database this record was read from
    input_index: int = -1  # position of the input file (priority order)
    row: int = -1  # position inside the input file
    # filled in by dedupe: all databases that contained this record, in priority order
    sources: list[str] = field(default_factory=list)

    @property
    def uid(self) -> str:
        return f"{self.input_index}:{self.row}"

    def completeness(self) -> int:
        """Score used to choose which duplicate to keep as the primary copy."""
        score = 0
        score += 4 if self.abstract else 0
        score += 3 if self.doi else 0
        score += 2 if self.authors else 0
        score += 1 if self.keywords else 0
        score += 1 if self.journal else 0
        score += 1 if self.volume or self.start_page else 0
        return score

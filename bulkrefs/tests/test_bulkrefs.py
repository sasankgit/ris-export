import json
from pathlib import Path

import pytest

from bulkrefs.api import (abstract_from_inverted_index, fetch_openalex, fetch_scopus,
                          openalex_work_to_record)
from bulkrefs.cli import load_specs, main, run_merge
from bulkrefs.dedupe import DedupConfig, deduplicate
from bulkrefs.models import Record
from bulkrefs.normalize import (author_surname, normalize_doi, normalize_title, parse_year)
from bulkrefs.readers import parse_bibtex, parse_nbib, parse_ris, read_file
from bulkrefs.writer import record_to_ris, write_ris_split

DATA = Path(__file__).resolve().parent.parent / "data"


# ---- normalization
def test_normalize_doi_variants():
    assert normalize_doi("https://doi.org/10.1000/ABC.1.") == "10.1000/abc.1"
    assert normalize_doi("doi:10.1000/xyz") == "10.1000/xyz"
    assert normalize_doi("not a doi") == ""


def test_title_and_author_normalization():
    assert normalize_title("<i>Robots</i>: Naïve  Tutors!") == "robots naive tutors"
    assert author_surname("Smith J.") == "smith"
    assert author_surname("Müller, Anna") == "muller"
    assert parse_year("2023///") == 2023


# ---- readers
def test_scopus_csv():
    recs = read_file(DATA / "scopus_sample.csv")
    assert len(recs) == 4
    assert recs[0].source_db == "Scopus" and recs[0].authors[0] == "Alvarez, Maria"
    assert recs[0].doi == "10.9999/jsrl.2021.001" and recs[0].year == 2021
    assert recs[2].abstract == ""  # "[No abstract available]" dropped
    assert '"quoted"' in recs[2].title


def test_wos_tab_delimited_with_stray_quotes():
    recs = read_file(DATA / "wos_sample.txt")
    assert len(recs) == 3 and recs[0].source_db == "Web of Science"
    assert recs[1].title.endswith('"synthetic" classroom trial')
    assert recs[0].doi == "10.9999/jsrl.2021.001"  # lowercased


def test_ris_wrapped_lines_and_doi_url():
    recs = read_file(DATA / "eric_sample.ris", "ERIC")
    assert recs[0].doi == "10.9999/set.2023.020" and recs[0].year == 2023
    assert recs[1].abstract == "First line of abstract second line of abstract."
    assert recs[1].title == "Robot-mediated math for grade three: wrapped abstract test"


def test_bibtex_accents_braces():
    recs = parse_bibtex((DATA / "acm_sample.bib").read_text(), "ACM")
    assert len(recs) == 2
    assert recs[1].title.startswith("Autonomous vs.")
    assert recs[1].authors[0] == "Kovacs, Anna"
    assert recs[0].start_page == "45" and recs[0].end_page == "52"


def test_nbib():
    recs = parse_nbib((DATA / "pubmed_sample.nbib").read_text())
    assert len(recs) == 2
    assert recs[0].doi == "10.9999/sjch.2022.005" and recs[0].year == 2022
    assert recs[0].authors == ["Moreau, Claire", "Novak, Peter"]
    assert recs[1].title == "Companion robots for vocabulary learning: a synthetic classroom trial"


# ---- dedup
def _r(title, doi="", year=2020, authors=("Smith, A",), src="A", idx=0, row=0, abstract=""):
    return Record(title=title, doi=doi, year=year, authors=list(authors), source_db=src,
                  input_index=idx, row=row, abstract=abstract)


def test_doi_exact_and_priority_attribution():
    res = deduplicate([_r("Different words", "10.1/x", src="B", idx=1),
                       _r("Totally other title here", "10.1/x", src="A", idx=0)])
    assert len(res.unique) == 1
    assert res.unique[0].source_db == "A" and res.unique[0].sources == ["A", "B"]
    assert res.clusters[0].methods == ["doi"]


def test_fuzzy_title_match_and_merge_prefers_abstract():
    a = _r("Robot tutors improve fractions learning in classrooms", abstract="")
    b = _r("Robot tutors improve fraction learning in classrooms.", src="B", idx=1,
           abstract="Has abstract", year=2021)
    res = deduplicate([a, b])
    assert len(res.unique) == 1 and res.unique[0].abstract == "Has abstract"


def test_negative_cases_not_merged():
    base = "Robot tutors improve fractions learning in classrooms"
    recs = [
        _r(base),
        _r(base, year=2023, src="B", idx=1),                     # year too far apart
        _r(base, doi="10.1/a", src="C", idx=2, authors=("Jones, B",)),   # other author
        _r("Social robots: a review", src="D", idx=3),            # short, different
        _r("Social robots: a reviews", src="E", idx=4),           # too short for fuzzy
        _r(base, doi="10.1/b", src="F", idx=5),                   # conflicting DOIs w/ first? first has no DOI
    ]
    res = deduplicate(recs)
    # recs[0] and recs[5] share author/year/title; only recs[5] has a DOI so they merge,
    # but DOI-conflict logic must stop 'C' (10.1/a) vs 'F' (10.1/b) even if authors matched.
    c = _r(base, doi="10.1/a", authors=("Smith, A",), src="C", idx=2)
    f = _r(base, doi="10.1/b", authors=("Smith, A",), src="F", idx=5)
    assert len(deduplicate([c, f]).unique) == 2
    assert len(deduplicate([c, f], DedupConfig(respect_doi_conflict=False)).unique) == 1
    assert len(res.unique) >= 4


def test_distinct_dois_stay_separate_through_a_doi_less_record():
    title = "Robots as peers for classroom fractions"
    records = [
        _r(title, doi="10.9999/one", row=0),
        _r(title, row=1),
        _r(title, doi="10.9999/two", row=2),
    ]
    result = deduplicate(records)
    assert result.duplicates_removed == 1
    assert {record.doi for record in result.unique} == {"10.9999/one", "10.9999/two"}


def test_sample_pipeline_counts(tmp_path):
    specs = load_specs(str(DATA / "manifest.json"), [])
    result, files, rows = run_merge(specs, tmp_path, 45, 15000, DedupConfig())
    assert result.total_in == 13 and len(result.unique) == 8
    by_db = {r["database"]: r for r in rows}
    assert by_db["Scopus"]["unique_contributed"] == 4
    assert by_db["Web of Science"]["duplicates_removed"] == 2
    assert by_db["ACM Digital Library"]["warning"].startswith("MISMATCH")
    assert by_db["TOTAL"]["unique_contributed"] == 8
    assert (tmp_path / "dedup_report.csv").exists() and (tmp_path / "search_log.json").exists()
    assert sum(f["records"] for f in files) == 8
    assert json.loads((tmp_path / "search_log.json").read_text())[0]["query"].startswith("TITLE-ABS-KEY")


# ---- writer
def test_ris_roundtrip_and_validity():
    r = Record(title='Line\nbreak "q"', abstract="a\r\nb", authors=["X, Y"], year=2020,
               doi="10.1000/z", journal="J", source_db="Scopus", sources=["Scopus", "ERIC"])
    text = record_to_ris(r)
    assert text.startswith("TY  - JOUR") and "ER  - " in text and '"' not in text
    for line in text.strip().splitlines():
        assert line[2:5] == "  -", line  # Covidence: two letters, two spaces, hyphen
    back = parse_ris(text)[0]
    assert back.title == "Line break 'q'" and back.doi == "10.1000/z" and back.source_db == "Scopus"


def test_split_by_size_and_count(tmp_path):
    recs = [Record(title=f"Title {i:02d}", abstract="x" * 500, source_db="Scopus", year=2020)
            for i in range(50)]
    one = len(record_to_ris(recs[0]).encode())
    files = write_ris_split(recs, tmp_path, max_bytes=one * 10 + 5)
    assert len(files) == 5 and all(f["bytes"] <= one * 10 + 5 for f in files)
    assert sum(f["records"] for f in files) == 50
    files2 = write_ris_split(recs, tmp_path / "c", max_records=20)
    assert [f["records"] for f in files2] == [20, 20, 10]
    # every file parses back and no record is lost
    total = sum(len(parse_ris(Path(f["path"]).read_text())) for f in files)
    assert total == 50


def test_sources_with_conflicting_filenames_are_kept_separate(tmp_path):
    records = [
        _r("Robot tutors", src="Scopus (review)"),
        _r("Peer robots", src="Scopus_review_"),
        _r("Classroom robots", src="scopus_review"),
    ]
    files = write_ris_split(records, tmp_path)
    assert len({Path(file["path"]).name.casefold() for file in files}) == 3
    for file, record in zip(files, records, strict=True):
        assert file["source"] == record.source_db
        assert parse_ris(Path(file["path"]).read_text(encoding="utf-8"))[0].title == record.title


def test_oversize_single_record_is_still_written(tmp_path):
    files = write_ris_split([Record(title="t", abstract="x" * 1000, source_db="S")], tmp_path, max_bytes=100)
    assert len(files) == 1 and files[0]["records"] == 1


def test_cli_end_to_end(tmp_path, capsys):
    rc = main(["merge", "--manifest", str(DATA / "manifest.json"), "--outdir", str(tmp_path),
               "--max-mb", "0.001"])
    assert rc == 0
    assert "8 unique" in capsys.readouterr().out
    assert list(tmp_path.glob("covidence_*.ris"))


# ---- API modules, against mocked HTTP only (no live calls were made)
def test_openalex_mocked():
    pages = [
        {"meta": {"count": 2, "next_cursor": "c2"}, "results": [{
            "id": "https://openalex.org/W1", "doi": "https://doi.org/10.1000/A", "display_name": "T1",
            "publication_year": 2021, "abstract_inverted_index": {"Hello": [0], "world": [1]},
            "authorships": [{"author": {"display_name": "Ann Lee"}}],
            "primary_location": {"source": {"display_name": "J"}}, "biblio": {"volume": "3"}}]},
        {"meta": {"count": 2, "next_cursor": None}, "results": [{"id": "https://openalex.org/W2",
            "display_name": "T2", "publication_year": 2020}]},
    ]
    calls = []

    def fake(url, params=None, headers=None):
        calls.append(dict(params))
        return pages[len(calls) - 1]

    recs, total = fetch_openalex("robot*", http_get=fake, env={"OPENALEX_API_KEY": "dummy"})
    assert total == 2 and len(recs) == 2 and recs[0].abstract == "Hello world"
    assert recs[0].authors == ["Lee, Ann"] and recs[0].doi == "10.1000/a"
    assert calls[0]["api_key"] == "dummy" and calls[1]["cursor"] == "c2"
    assert abstract_from_inverted_index(None) == ""


def test_scopus_requires_env_key_and_parses_mock():
    with pytest.raises(RuntimeError):
        fetch_scopus("x", env={})
    page = {"search-results": {"opensearch:totalResults": "1", "entry": [{
        "dc:title": "T", "dc:description": "Abs", "prism:coverDate": "2022-05-01",
        "prism:doi": "10.1000/S", "prism:publicationName": "J", "authkeywords": "a | b",
        "author": [{"authname": "Smith J."}], "eid": "2-s2.0-1"}], "cursor": {"@next": "n"}}}
    empty = {"search-results": {"opensearch:totalResults": "1", "entry": [], "cursor": {"@next": "n"}}}
    seq = iter([page, empty])
    seen = {}

    def fake(url, params=None, headers=None):
        seen.setdefault("headers", headers)
        return next(seq)

    recs, total = fetch_scopus("q", http_get=fake, env={"SCOPUS_API_KEY": "dummy"})
    assert total == 1 and recs[0].keywords == ["a", "b"] and recs[0].year == 2022
    assert seen["headers"]["X-ELS-APIKey"] == "dummy"

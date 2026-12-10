# Tool survey: getting records from databases into Covidence

Prepared 2026-12-10. Status tags: **[verified]** = read on the cited page during this survey;
**[unverified]** = from memory, a secondary source, or not confirmable (treat as a to-do).
Pages marked "stored copy" were fetched through a cache and may be slightly older than today.

## 1. Project facts (from the protocol and library meeting)

- Sources in the protocol (draft `EduBot_Review_02122026.docx`, 3.2): Scopus, Web of Science, ERIC, IEEE Xplore, ACM Digital Library, PsycINFO, plus citation chasing from five seed reviews.
- Library advice (meeting notes): start with Scopus, then add the other databases; Covidence import via files "should be pretty easy", **merging across databases is the hard part**; citationchaser (https://estech.shinyapps.io/citationchaser/) for chasing; TERA for search-string translation.
- Draft Scopus string (3.3): `TITLE-ABS-KEY ( ("robot* tutor*" OR ... OR "companion robot*") AND ( teach* OR educat* OR "learn*" OR pedagog* OR classroom* OR tutor* OR "peer" OR OR pupil* OR school* OR lesson) AND NOT ( "robot surgery" OR "robot-assisted surgery" OR "robotic surgery" OR "search and rescue" ) ) AND PUBYEAR > 2010`
- Two issues in that draft worth fixing before the search is logged: it contains a stray `OR OR`, and `PUBYEAR > 2010` excludes 2010 although eligibility says "2010-present" (`> 2009` would include it).
- Date range: 2010-present, English.

## 2. Covidence import: official specs  [verified]

| Item | Spec | Source |
|---|---|---|
| Formats | EndNote XML, PubMed text (.txt/.nbib/.xml), RIS text (.ris/.txt). Anything else must go through EndNote/Zotero first. | https://support.covidence.org/help/study-imports ; https://support.covidence.org/help/troubleshooting-reference-imports |
| File size | up to 50 MB per file | same |
| Record count | unlimited overall, but files with more than 15,000 references should be split into batches of 15,000 or fewer | study-imports page |
| Concurrency | one file at a time; unlimited number of imports | study-imports page |
| Source label | optional, one per import (custom sources allowed). If a file mixes sources, Covidence suggests assigning one and splitting later on the Import history page. | study-imports page |
| RIS pitfalls | each line must be two letters, two spaces, hyphen (`TY  - `); stray quotation marks around tags (`"A1`) break parsing; abstracts must be in the file (Google Scholar exports lack them) | troubleshooting page |
| Undo | if screening has not started the import can be undone; afterwards a reset loses votes, tags and notes | troubleshooting page |
| Field mapping (which RIS tags become which Covidence field) | **not documented on these pages** [unverified]; test project needed | - |
| File encoding | not stated [unverified]; this tool writes UTF-8 | - |

### How Covidence de-duplicates  [verified]
Source: https://support.covidence.org/help/how-does-covidence-detect-duplicates (stored copy)

- Runs automatically on import: each import is checked within itself and against all earlier imports; the earliest copy stays primary.
- Compared fields: **title** (exact after basic normalisation: punctuation ignored, Unicode kept), **year** (exact), **volume** (exact, ignoring special characters) and **author** ("sufficiently similar").
- Not caught: titles that differ in wording (e.g. a shortened title), and, per the page, DOI/issue/pages are not listed as compared. Conference vs. journal versions, records with missing volume or year, and subtitle differences are therefore likely to survive into screening [inference from the stated rules; confirm in a test project].
- Consequence: pre-deduplicating on DOI and fuzzy title before import is worthwhile, and Covidence remains a second safety net.

## 3. Source databases: what can be scripted

| Source | Automated access | Cost / access | Limits | Still manual? |
|---|---|---|---|---|
| **Scopus** | Scopus Search API; Python wrapper **pybliometrics** (https://pybliometrics.readthedocs.io/en/stable/access.html) | Needs an Elsevier API key and an institution that subscribes to the Scopus **API** (recognised by IP range/VPN or InstToken). Up to 10 keys per profile. Some calls work without a subscription (ScopusSearch `subscriber=False`, AbstractRetrieval `view=META`). [verified] ETH's API entitlement: **not checked**. | 20,000 search requests/week per key; 9 requests/s (HTTP 429 above); 200 results/request in STANDARD view, 25 in COMPLETE; 5,000 results max without cursor pagination (https://dev.elsevier.com/api_key_settings.html, stored copy) [verified]. Whether abstracts need COMPLETE view: believed yes [unverified]. | Web UI export is the fallback: up to 20,000 "citations only" CSV, 2,000 for other options (https://libguides.lib.umanitoba.ca/SRresourcesForLibrarians/ExportLimits; Bath guide says 20,000 per export https://library.bath.ac.uk/scopus/saving-search-results) [verified, secondary]. Split larger sets by date range. Whether Elsevier terms permit AI/text-mining of API output: **unverified, check before using AI screening on Scopus data**. |
| **Web of Science** | Starter API (core metadata) and Expanded API (adds abstracts, citation detail) via Clarivate developer portal (https://developer.clarivate.com/apis/wos-starter) | Key per application. Free trial plan: 1 req/s, 50/day, open to anyone; Institutional Member plan: 5 req/s, 5,000/day (stored copy) [verified]. Expanded API needs institutional access approved by Clarivate; ETH status **not checked**. | UCL guide: keys are shared institution-wide, contact the library for "tens of thousands" of records, and the API terms state the data "should not be used with AI tools" (https://library-guides.ucl.ac.uk/web-of-science/bulk-access) [verified, secondary]. This matters because the team considers AI as a third screener. | Web UI export is capped per file; sources disagree: "up to 1000" per batch and "Fast 5000" with minimal metadata (UCL https://library-guides.ucl.ac.uk/web-of-science/exporting), "500", with registered users up to 5000 (Manitoba page above). Treat the cap as **a few hundred to 5,000 depending on option and account** and export in record ranges. Official Clarivate help page gives no number (https://webofscience.help.clarivate.com/en-us/Content/export-records.htm) [verified]. Full record (with abstract) is needed, not "minimal". |
| **OpenAlex** | REST API, cursor paging; Python client pyalex (https://github.com/J535D165/pyalex) | Free account key gives USD 1/day of usage; list queries ~USD 0.0001, search ~USD 0.001 per call; singleton lookups free; paid tiers from USD 5,000/yr (https://help.openalex.org/access/pricing/, https://help.openalex.org/api/authentication/) [verified; API keys became mandatory in 2026 per search snippets, see https://groups.google.com/g/openalex-users/c/rI1GIAySpVQ, unverified detail]. | `per_page` max 100; basic paging stops at 10,000, use cursor; 30 req/s with free key [verified]. Abstracts come as an inverted index (reconstructed in `bulkrefs.api`). Boolean syntax differs from Scopus; wildcard support in search is **unverified**. Not a protocol source, but useful for sanity checks, seed-paper coverage and citation chasing. | Query translation. Coverage differs from Scopus/WoS, so it supplements rather than replaces them. |
| **PubMed** | NCBI E-utilities (ESearch/EFetch), Biopython `Bio.Entrez` | Free; API key raises the limit from 3 to 10 requests/s (https://ncbiinsights.ncbi.nlm.nih.gov/2017/11/02/new-api-keys-for-the-e-utilities) [verified]. | Per-request record caps (ESearch retmax ~10,000) [unverified; official page blocked in this session]. Covidence also takes PubMed format natively. | Not a protocol source (education/robotics rather than biomedical); `.nbib` reader included only for completeness. |
| **ERIC** | Public ERIC API exists (IES) [unverified] | free [unverified] | unknown | Library exports in RIS/CSV from the web interface are the safe route. Thesaurus is the reason to include it (meeting notes). |
| **IEEE Xplore, ACM DL, PsycINFO** | IEEE Xplore has a metadata API requiring a key [unverified]; ACM has no public search API [unverified]; PsycINFO via Ovid/EBSCO only | institutional | Ovid: 2,000 per export, ranges allowed; EBSCO: 25,000 by emailed link, 1,500 via folder [verified, secondary: Manitoba page above]. IEEE/ACM limits **not found** | Manual export (RIS/BibTeX/CSV), then run through this tool. |

**Bottom line for databases:** only Scopus (and OpenAlex) can realistically be fully scripted, and only if the ETH API entitlement exists. Web of Science, ERIC, IEEE, ACM and PsycINFO need a manual export per database, repeated in chunks when over the cap. The value of scripting is therefore the **merge/dedupe/split/log** step after export, not the export itself.

## 4. Reference formats and conversion

| Tool | What it does | Cost | Notes |
|---|---|---|---|
| **rispy** (https://pypi.org/project/rispy/) | Python RIS reader/writer | free, MIT [licence unverified] | Good library; installed and tried in this session. The tool here uses its own small RIS reader/writer so that wrapped lines, stray bytes and unknown tags in database exports are tolerated and the exact bytes written are controlled for Covidence. Swapping to rispy is straightforward. |
| **Zotero Web API** (https://www.zotero.org/support/dev/web_api/v3/basics) | Read/write a library; `format=ris|bibtex|csljson|csv` export; max 100 items per request via `limit`/`start`; 429/Backoff headers; key via header [verified] | free | Useful if the team insists on Zotero as the working library; not needed for the pipeline below. |
| **Zotero duplicate detection** (https://www.zotero.org/support/duplicate_detection) | Compares title, DOI, ISBN; then year (within one year) and at least one author surname plus first initial; merge keeps collections/tags; works only within one library; cannot mark false positives [verified, stored copy] | free | Manual, per merge-click; fine for small sets, slow and not logged for thousands. |
| EndNote XML | accepted by Covidence | licensed | Not needed; RIS is simpler. |

## 5. Deduplication tools

| Tool | What it is | Cost | Limits |
|---|---|---|---|
| **ASySD** (https://pmc.ncbi.nlm.nih.gov/articles/PMC10483700) | R package and Shiny web app; accepts EndNote XML, RIS, BibTeX; standardises metadata, exact-match rules on field combinations, Jaro-Winkler scoring, manual-review queue for borderline pairs; sensitivity 0.95-0.99 and specificity above 0.99 on preclinical datasets [verified] | free, open source | Developed only on preclinical datasets; accuracy depends on metadata quality; web app struggles above about 50,000 records; needs R [verified]. Not evaluated on engineering/education records. |
| **Deduplicator (TERA)** (https://www.rch.org.au/rch-library/Research_tools/Evidence_review_automation_tools/) | Web tool that marks duplicates in uploaded results; you download the deduplicated set [verified] | TERA free for one project, subscription for more (same page) [verified] | Matching rules/limits not confirmed [unverified]; manual upload/download, no log of decisions beyond the file. |
| **Zotero merge** | see above | free | manual |
| **Covidence** | see section 2 | licence (ETH library may provide one, per meeting) | exact title+year+volume+similar author |
| **This repo (`bulkrefs`)** | DOI exact, then normalised title + year (+/-1) + first author, rapidfuzz ratio; conservative guards (different DOIs stay separate); full cluster report | free | Rule-based, tested only on synthetic data here; no manual-review UI (borderline pairs are just not merged; adjust `--title-threshold`). |
| A 2026 *Scientometrics* paper "An open-source tool for merging data from multiple citation databases" appeared in search results | not read [unverified] | - | worth a look by the lead before extra development |

## 6. Systematic-review suites

**TERA** (https://www.rch.org.au/rch-library/Research_tools/Evidence_review_automation_tools/) [verified for the tool list]: Polyglot Search Translator (PubMed/Ovid to other databases; does not remap thesaurus terms), MeshMate, Word Frequency Analyser, SearchRefiner, Deduplicator, Screenatron, SpiderCite (one-level forward/backward citations), etc. It helps with **search-string translation and deduplication**, but does not fetch from Scopus/WoS or write Covidence files. The library meeting already points to TERA for string translation. Its translator targets PubMed/Ovid syntax as source; whether it accepts a Scopus string as input is **unverified**.
**citationchaser** (https://estech.shinyapps.io/citationchaser/) for the forward/backward chasing in the protocol, as recommended by the library [meeting notes; tool not tested].

## 7. Decision

No existing tool covers database export through to Covidence-valid, split, logged RIS. Existing pieces cover fragments: Scopus API/pybliometrics (fetch), Zotero (manual merge), ASySD/Deduplicator (dedupe, R/web, manual steps), Covidence (own dedupe). Recommendation: **keep manual export for WoS/ERIC/IEEE/ACM/PsycINFO, optionally script Scopus/OpenAlex, and use the small `bulkrefs` tool in this repo for merge, dedupe, split and logging**, then validate the first import in a Covidence test project. Zotero is no longer needed in the path.

## 8. Not verified in this survey
Real Covidence import; ETH Scopus/WoS API entitlements; live API behaviour (all fetchers tested on mocked responses only); Scopus COMPLETE-view cursor behaviour; WoS/IEEE/ACM/ERIC exact caps; terms of use on AI processing of API data; RIS tag-to-field mapping in Covidence.

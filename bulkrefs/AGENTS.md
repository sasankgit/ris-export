# Task 1: Bulk paper extraction -> Covidence import

## Context
We are running a systematic review on robot-mediated learning (project draft: `EduBot_Review_02122026.docx`, base review: Belpaeme et al. 2018). Screening is done in **Covidence** and starts **mid-January 2027**. This task must be finished before then (~5 weeks from the kick-off).

## Goal
Find, or build, an automated way to get many papers out of bibliographic databases (Scopus, Web of Science, others in the protocol) and into Covidence, replacing the manual flow:

    database -> manual export -> citation manager (e.g. Zotero) -> Covidence

The deliverable is a documented, reproducible pipeline (existing tool, or a small script/tool we write) that a teammate can run without help.

## Constraints
- Covidence accepts only **EndNote XML**, **PubMed format**, or **RIS** text files, **max 50 MB per file** (split large exports).
- Output must be valid enough that Covidence imports it without errors, with fields preserved (title, abstract, authors, year, DOI, journal, source database).
- Must handle **deduplication/merging across databases** (Covidence also dedupes, but check what it does and does not catch).
- Must respect database terms of use and API access limits (check ETH institutional access/API keys).
- Must be reproducible and logged (search string, date, database, number of hits), since the review needs PRISMA-style reporting.

## What to investigate
1. Do existing tools already do this? Candidates to check: Scopus API (Elsevier/pybliometrics), Web of Science APIs, OpenAlex/Crossref, Python packages for RIS/EndNote export (e.g. `rispy`), Zotero API/CLI, open-source SR tools (e.g. TERA, deduplicators such as the Deduplicator, ASySD, Zotero dedupe).
2. Which database exports can be scripted vs. which need manual export (and what record limits apply per export).
3. Whether to write our own script: query -> fetch -> normalize -> dedupe -> write RIS/XML (split <50 MB) -> import into Covidence.

## Reference material (in the shared folder)
- ETH Library guide: https://library.ethz.ch/en/researching-and-publishing/systematic-reviews.html
- `Meeting with ETH Library Systematic Literature Support.docx`
- `EduBot_Review_02122026.docx` (search string / databases / inclusion criteria)
- `Tasks_overview.xlsx` (who is on which task)

## Steps
- [ ] Read the library meeting notes and ETH guide; list the databases and the final search string from the protocol
- [ ] Survey existing tools; write a short comparison (what each automates, cost, access, limits)
- [ ] Decide: use existing tool vs. build own
- [ ] Prototype on a small query; verify import in Covidence (test project)
- [ ] Test at full scale (file size limits, dedup results)
- [ ] Write a short how-to for the team
- [ ] Report back to the lead before mid-January

## Rules for agents working here
- Do not run searches against paid/licensed APIs without confirming credentials and quotas with the user.
- Never commit API keys; use environment variables.
- Keep scripts in `src/`, sample/test exports in `data/`, notes in `docs/`.
- Do not read or summarize the paper PDFs in the shared folder for this task; they are irrelevant to the technical work.

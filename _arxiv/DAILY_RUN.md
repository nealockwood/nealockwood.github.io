# Daily arXiv digest

This site lists the public arXiv metadata found in the subscriber's econ daily arXiv mailing. No mailing metadata, email addresses, or private scoring feedback belongs in this repository or in the generated pages. Restrict changes to _arxiv/ and arxiv/; preserve other jobs on this repository.

The scheduled publisher checks at 06:00 America/New_York, including weekends. On days without a new mailing it leaves the latest report in place. It does not send routine email or chat alerts. The date tabs show the latest five available reports rather than five calendar dates.

## Report inputs and build

- `arxiv/data/YYYY-MM-DD.json`: ordered, validated, unique list of public paper records from the matched mailing.
- `arxiv/data/YYYY-MM-DD.scores.json`: ten-point score object for every distinct ID, as documented in `interest_profile.md`. Legacy days are supported and labeled.
- Where revised papers lack abstracts, enrich by arXiv ID from public metadata before scoring when possible; do not fabricate. Keep all records in the report even if an abstract is unavailable.
- `python3 _arxiv/arxiv_report.py build arxiv`: validate and rebuild index plus five date tabs. Never publish incomplete score coverage.
- Use a clean isolated checkout and stage only intended arXiv files. Retry once on a clean rebase if an unrelated bot advances main; stop if today's input or scores changed concurrently. Confirm main and Pages deployment after push. Do not re-publish an identical ten-point run.

# Influence-network fixtures

`annex-sample.txt` is synthetic: a few rows in the layout `pdftotext -layout` gives for annex 1 of
VIGINUM's Portal Kombat report (a heading, a legend beside the first rows, a footnote, a name cut
at a hyphen, a repeated name in other case, and a row after annex 2 that is not read). The names
are made up, each with `irrtest` in it, and are registrable domains under the Public Suffix
List (the skill takes no exact-host entry). `scripts/dev/refresh_networks.py`
reads it in `tests/test_networks.py`.

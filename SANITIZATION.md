# Sanitization report (2026-12-26)

Scope: every file in this repository at the commit that adds this report.

## Not included
- Data from real (non-lab) hosts: two read-only field observations exist
  but are not part of this repository. The article cites only their
  anonymized aggregates.
- The VM's SSH key pair, known_hosts, cloud-init user-data and disk
  images (`scripts/create_vm.sh` generates fresh ones; `vm/` is ignored).
- Local paths of the machine that ran the campaign: drivers resolve the
  repository root from their own location.
- Editorial drafts of the article.

## Included as is
Every lab run, including excluded runs and the pass that ran without
Headroom, each with its reason (see results/*/RESULTS.md and
results/charts/columns.json). The Headroom store of each run
(`raw/**/hrhome/headroom.db`) is kept: it describes only the lab VM.

## Checks run (all over the full tree, .git excluded)
| Check | Result |
|---|---|
| Personal, company, host and path terms (author's local user and host names, company domain, field host names, private address range of the field hosts, ssh user@host forms, local project path) | 2 files matched, both false positives: `raw/a/runs/A2/clean-3/client.csv` (a latency value 172.167 ms) and `scripts/create_vm.sh` (the file name of the key it generates) |
| IPv4 addresses in json, txt, log, md, csv, conf | 9,255 occurrences, distinct prefixes only 127.0.0.x and 0.0.0.0 (VM loopback) |
| Private keys, SSH public keys, GitHub tokens (by content) | none |
| Key, known_hosts, disk image, user-data files (by name) | none |
| Scanner self-test | a planted public IP and a planted user@host were both detected |

Excluded and rerun runs are listed in the results and in the
`valid_for_scoring` column of the chart data.

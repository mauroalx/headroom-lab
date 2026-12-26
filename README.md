# headroom-lab

Experiments, raw data and analysis behind the article *Headroom: What to Check
on Your Linux Server Before Going to Production*. Three failure modes were
reproduced in a disposable VM and the diagnosis of
[Headroom](https://github.com/mauroalx/headroom) 0.3.1 was scored against
answers written down before each run. Negative and inconclusive results are
kept, as are runs that were excluded, with the reason.

| Scenario | What is reproduced | Design (pre-registered) | Results |
|---|---|---|---|
| A | TCP accept-queue overflow: kernel cap, application backlog, slow `accept()` | [methodology/scenario-a.md](methodology/scenario-a.md) | [results/a/RESULTS.md](results/a/RESULTS.md) |
| B | Service open-file limit vs `limits.conf` | [methodology/scenario-b.md](methodology/scenario-b.md) | [results/b/RESULTS.md](results/b/RESULTS.md) |
| C | cgroup CPU quota throttling on an idle machine | [methodology/scenario-c.md](methodology/scenario-c.md) | [results/c/RESULTS.md](results/c/RESULTS.md) |

The design files include later amendments, each dated and explained (for
example, scenario A's load was redesigned after a 10 s smoke test and before
any campaign run).

## Tool under test

Headroom 0.3.1, tag `v0.3.1` at `2eb6fe166e45af0be42d3d296afa44b97e6bd1be`,
release binary sha256
`086a41af233c9f62171865a019a4f07025f4522771275d4350796cb416fe7260`
(tarball `headroom-0.3.1-x86_64-linux-musl.tar.gz`, sha256
`de1cb54a4ed8403abe41a409543a17917f983db739b961522b3389336c61520c`).
The tool was not modified during the campaign. A defect found here is
[mauroalx/headroom#20](https://github.com/mauroalx/headroom/issues/20).

## Environment

- Host: Intel Core i5-13500T (hybrid; vCPUs pinned to two P-cores), Linux
  7.0, QEMU 10.2.1 with KVM, CPU governor `powersave` (not changed).
- Guest: Debian 13 genericcloud image, kernel 6.12.122, 4 vCPUs, 4 GiB,
  Python 3.13.5, iproute2 6.15.0, tcpdump 4.99.5, sysstat 12.7.5, GNU time 1.9.
  Exact versions and sysctls: [results/a/vm-environment.txt](results/a/vm-environment.txt).
- All test programs use the Python standard library only.

## Layout

```
methodology/   pre-registered designs, hypotheses, expected answers, amendments
scenarios/a|b|c/  servers, clients, per-run runners (in the VM) and campaign drivers (on the host)
scripts/       create_vm.sh, export_charts.py
results/       consolidated results, campaign logs, per-run JSON, chart data (results/charts)
raw/           every run's raw files (client CSV, nstat, ss, mpstat, pcap, headroom JSON and store)
```

`raw/a-complement/runs-comp` is a pass that ran the load **without**
Headroom because of a driver bug (documented in results/a/RESULTS.md); it is
kept as extra load replicates only.

## Chart data

`results/charts/runs_a.csv`, `runs_b.csv`, `runs_c.csv`: one row per run,
with conditions, window timings and outcomes; units and definitions in
`results/charts/columns.json`. Regenerate with:

```sh
python3 -I scripts/export_charts.py raw /tmp/charts && diff -r /tmp/charts results/charts
```

## Reproducing

1. `scripts/create_vm.sh` downloads and checks the Debian image, creates the
   VM in a memory-capped user scope and writes `vm/vssh`. Set `CPUS` to two
   physical cores of your host.
2. In the VM: `sudo apt-get install -y tcpdump sysstat time`; copy the
   Headroom 0.3.1 binary (verify its sha256 above) to `/home/lab/headroom`,
   and the scenario directory's files to `/home/lab` (scenario A) or
   `/home/lab/b`, `/home/lab/c`. Scenario B also needs
   `/etc/security/limits.d/90-hlab.conf` with `* soft nofile 65536` and
   `* hard nofile 65536` (inside the VM only).
3. From the host: `scenarios/a/campaign.sh`, `scenarios/b/campaign_b.sh`,
   `scenarios/c/campaign_c.sh`. They stop if the host has less than 2 GiB
   of available memory. Copy `/home/lab/runs*` back and run the analysis
   scripts (`scenarios/a/analyze.py`, `scenarios/c/analyze_c.py`).

Absolute latencies depend on the machine; the mechanisms and Headroom's
verdicts are what the experiments test.

## Integrity and sanitization

`SHA256SUMS` lists every file in this repository except itself.
`SANITIZATION.md` records what was excluded and the checks run before release.

## License

Code: Apache License 2.0 (`LICENSE`), as Headroom. Data and text under
`raw/`, `results/` and `methodology/`: CC BY 4.0 (`LICENSE-DATA`).

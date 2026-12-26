## Summary

For FD-001/FD-002/FD-003, the plan's **Verify** step reads the limit of the process ID recorded in the review. The same plan says the unit must be restarted for the new limit to apply, and a restart gives the service a new PID, so the verify command then reads a process that no longer exists (or, after PID reuse, an unrelated one).

## Affected version

0.3.1 (`raise_nofile()` in `src/rules/fd.rs`: `verify: vec![format!("grep 'Max open files' /proc/{}/limits", p.pid)]`).

## Reproduction

1. Run a network service under systemd with the default soft `RLIMIT_NOFILE` (1024) and let it reach the limit.
2. `sudo headroom inspect`, then `sudo headroom plan latest`.
3. Apply the step (override with `LimitNOFILE=`, restart the unit), then run the printed verify command.

## Expected

The verify step checks the limit of the service as it runs after the restart, for example:

```
pid=$(systemctl show -p MainPID --value <unit>); grep 'Max open files' /proc/$pid/limits
```

(For containers, the equivalent lookup of the container's current main PID.)

## Observed

```
━━ Step 1. Raise the open-file limit of python3 to 65,536 [FD-001]
...
Restart: <unit>.service must be restarted; active connections will be dropped
...
Verify:
  $ grep 'Max open files' /proc/6073/limits
  $ systemctl show '<unit>.service' -p LimitNOFILE
```

`6073` is the PID at inspection time. After the restart the first command fails with "No such file or directory".

## Notes

- The read-only `verify.sh` written by `plan --output-dir` already re-reads `MainPID` for units (`src/engine/planner.rs`), so only the printed Verify lines are affected.
- The same plan lists one change three times (once per FD rule) while writing a single override; separate presentation issue, mentioned for context.
- Found while evaluating 0.3.1 in a lab; no fix is part of this report.

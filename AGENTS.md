# Meeting Cost Tracker agent guidance

This Python CLI analyzes Microsoft Graph calendar events and estimates participant-time costs. `src/meeting_cost_tracker/` separates CLI/configuration, Graph access, cost calculation, and reporting. Read [README.md](README.md), [SECURITY.md](SECURITY.md), and the declared entry points in `pyproject.toml` before changes.

## Working and verification

Use Python 3.10+ and `python -m pip install -e ".[dev]"` for the declared development environment. Check `mct --help` from an installed package for CLI changes; do not invoke `mct analyze` as a harmless smoke test because it can authenticate and read a real calendar. Exercise calculations and reporting with synthetic meetings and rates instead.

Run `python -m pytest -q tests` in the installed development environment. For a calculation-only change, `python -m pytest -q tests/test_meeting_costs.py -k "not export"` exercises the calculator and console report without loading Graph. Add focused tests for any behavior you change and include the export and installed entry-point tests in the full run. Create synthetic meetings with `Meeting` and `MeetingAttendee` from `meeting_cost_tracker.meeting`. The Graph adapter converts SDK events into those records.

## Privacy and release boundaries

Require a user-configured client ID; retain `common` as the tenant default for multi-tenant use. Never introduce shared credential defaults. Preserve least-privilege calendar access, user-only token-cache permissions, confidential per-person rates, and secure report storage. Do not commit tokens, cost models, real attendee lists, or reports. Calculations are estimates from configured rates, not verified payroll costs. The security page documents a filesystem-protected token cache; do not claim encryption without inspecting implementation.

CLI options must be verified in `cli.py`; documentation alone is insufficient. Export and analysis are distinct read/write surfaces. Inspect the Windows MSI workflow and build script before tag/release work; publishing, installation, or live Graph access requires the exact authorized scope.

## Secret gate before publication

Before publishing the current PR branch, commit the complete candidate and run
`python3 -I scripts/secret_gate.py --base refs/remotes/origin/master`.
On native Windows PowerShell, run
`& "$env:MTG_SECRET_GATE_PYTHON" -I scripts/secret_gate.py --base refs/remotes/origin/master`.
Require the gate's exit code 0 (`$LASTEXITCODE` in PowerShell);
missing tooling/authentication, scan errors and skipped scans block publication.
Then run the existing repository gates. Repeat after changing outgoing commits.
Push exactly the scanned HEAD. This PR scan covers the current branch against its
fetched intended base; other refs, multi-ref pushes and rewritten history require
`--pre-push` with Git's complete ref-update stream. Stop if any pushed ref is
uncovered. See [secret scanning](SECRET-SCANNING.md) for base selection, new branches,
pre-push input and prerequisites. Preserve GitGuardian App, CI and Gitleaks checks.

For a non-default PR target, fetch its destination and pass that exact ref to
`--base`; the remote default is not a substitute for a release/maintenance base.

The secret gate requires Python 3.11+ and approved ggshield >=1.56.1,<2.

Explicit bases require fully qualified refs such as `refs/remotes/origin/master`
or full commit SHAs; ambiguous short names block with exit 20.

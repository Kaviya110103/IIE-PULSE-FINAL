# Graduate Completion QA

Base branch: qa. No production deployment or database recovery was performed.

Production promotion: approved PR #35 was merged into qa as cafba85. Its source changes were applied onto origin/main without copying QA-only mobile targets. Existing production frontend/backend/mobile targets remain https://iiepulse.indrainstitute.com. Production configuration, Django system checks and strict migration consistency passed locally; the production frontend build also passed. Live production and its database were not accessed.

## Scope

- Staff My Graduates: Report and Complete actions, confirmation, and a faded disabled Completed state after handoff.
- Newly graduated students enter counsellor/admin completed lists only after handoff. Existing historical and issued records remain visible without fabricated handoff dates.
- Counsellor All Students: Complete below Assign, replacing the remove-assignment icon. Confirmation selects the course/batch for multi-course students.
- Counsellor completion reconciles existing graduate records without duplicate creation or overwriting historical snapshots/completion dates.
- Existing certificate request checks and admin generation remain required. Completion does not generate or request a certificate automatically.
- Other active courses remain active. Attendance, session confirmations, fees and reports are preserved.

## Validation

- Clean QA worktree full backend regression: 244 tests, 2 skipped, all remaining tests passed.
- Isolated MySQL completion regression: 19 tests passed; temporary test database removed by Django.
- Local QA runner with strict migration validation: all six checks passed (configuration, Django system check, migration consistency, frontend build, mobile TypeScript, Expo configuration).
- Headless Chrome at 1440px and 390px: staff handoff, historical records, cancel/error/success, reload persistence, and counsellor certificate actions passed using mocked API records.
- Headless Chrome at 1440px and 390px: counsellor Complete placement, removed assignment icon, course selection, cancel/error/success and list refresh passed using mocked API records.
- Scoped git whitespace validation passed.

## Database Safety

Migration 0098 only adds three handoff fields. Default false preserves legacy visibility; historical timestamps are not backfilled.

Before the local migration, a complete local database backup was taken. Existing counts across 76 models, original graduate fields/snapshots/certificate dates, and fee aggregates were verified unchanged after migration. No production database was accessed.

For a later approved deployment, take a complete database backup and apply migrations before restarting the updated application. Do not deploy the new application against the old schema.

## Notes

- Existing PDF evaluation and bundle-size build warnings remain; no dependency upgrades are included.
- Production targets, credentials, generated build files, dependency directories, and unrelated local changes are excluded from this PR.
- Browser interaction checks used mocked records; full backend tests exercised actual isolated test databases.

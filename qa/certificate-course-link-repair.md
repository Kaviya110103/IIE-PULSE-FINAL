# Historical Certificate Course Links

## Production Promotion

PR #36 was merged into qa as 2af8edf and passed GitHub QA. Its approved source, migration, tests and CI regression step were applied onto main while retaining the existing production frontend/backend/mobile targets at https://iiepulse.indrainstitute.com. No QA-only API settings, credentials, generated builds or database backups are included. Production configuration, Django checks and strict migration consistency were verified locally. This promotion does not execute the historical repair or access the live database; the backup, migration and reviewed mapping steps below remain necessary.

## Root Cause

Historical graduate records store course names and batch snapshots. Ravi's record 73 stores `A+N+ - CCNA`; its old batch no longer exists, and production course 41 is now named `A+,N+ & CCNA (200-301)` with 110 configured hours. Name-only lookup cannot connect these records. Editing Total Hours on the renamed course does not repair the missing relationship.

## Permanent Protection

- Migration 0099 adds nullable `CompletedStudent.certificate_course` with `SET_NULL`; it does not alter historical data or automatically guess mappings.
- New course completions retain their course ID. Completion lookup also uses this ID to avoid duplicate graduation after a rename.
- Certificate hour/title lookup prefers that ID over mutable batch/name fallback.
- Course renames through the existing course API pin uniquely identifiable legacy links before the name changes. Ambiguous or conflicting evidence is not linked.
- Explicit course Total Hours continue to override historical hours. Missing configured hours retain the existing weekly duration fallback.
- Original completion/issue dates, course-name snapshots, reports, attendance, sessions and saved certificate values are not rewritten by mapping.

## Approved Production Repair Procedure

These commands are prepared for review. They were not run against production. Do not run them until the code has been reviewed/deployed and a complete production database backup has been taken and verified. Apply migration 0099 before restarting the updated application. Do not roll back the schema while the new application is running.

First preview the individually reviewed Ravi mapping:

```bash
python manage.py link_certificate_courses --completed-id 73 --course-id 41 --expect-course-name 'A+N+ - CCNA'
```

Verify the output identifies student `IIE-100FT-STU056`, target course 41, the renamed CCNA course and `configured_hours: 110`. Preview reports `changed: 0` and performs no record updates.

Only after explicit approval and backup verification:

```bash
python manage.py link_certificate_courses --completed-id 73 --course-id 41 --expect-course-name 'A+N+ - CCNA' --apply --backup-confirmed
```

This only fills the missing course link. Repeating it reports `changed: 0`. Existing links cannot be replaced. A missing graduate, mismatched historical name or conflicting course evidence stops the operation without partial updates.

To inventory other records without modifying them:

```bash
python manage.py link_certificate_courses --auto
```

Review `unresolved` and `ambiguous` rows separately. They require reliable historical evidence and individually approved mappings; do not select a course by similarity or guess certificate hours. The `--auto --apply --backup-confirmed` mode is available only for reviewed exact-name/batch matches and is not part of the approved single-record repair above.

## Local Validation

- Clean QA branch: 53 focused certificate, course-hours/title, graduate and multi-course tests passed on SQLite, including the extra post-rename duplicate-graduation regression.
- Full backend regression: 258 tests, 2 skipped; all remaining tests passed. The final additional stale-batch-ID guard was also covered by the focused rerun.
- Clean QA worktree full backend regression: 254 tests, 2 skipped; all remaining tests passed. Its latest additional duplicate-graduation test passed in the 53-test focused rerun above.
- Isolated MySQL certificate regression: 35 tests passed, including the actual renamed-course PDF scenario; the temporary test database was removed by Django.
- Regression reproduces the missing-batch/renamed-course 409, previews and applies an explicit link, opens a PDF containing 110 Hours, and verifies all other graduate fields remain unchanged.
- Coverage includes future rename protection, live hours changes, weekly fallback, course deletion, wrong mapping rejection, read-only serializer fields and repeated execution.
- Before local migration 0099, a complete local database backup was taken. All 78 application model counts and every original graduate field were unchanged after migration. No historical links were automatically filled.
- Ravi's local mapping was previewed only (`changed: 0`); local course 41 still has its original name and no explicit Total Hours. Production's 110-hour configuration was reproduced in isolated test fixtures instead of changing local course data.
- Actual local Ravi issued certificate returned HTTP 200 with a one-page PDF; original completion/issue dates and report snapshot were verified unchanged.
- Clean local strict QA passed: configuration, Django system checks, migration consistency, frontend production build, mobile TypeScript and Expo configuration.
- GitHub QA now runs the focused completion/certificate regression suite before its existing build checks. HTTP tests explicitly disable HTTPS redirects only in the isolated CI test process.

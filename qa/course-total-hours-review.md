# Course Total Hours

## Behavior

- Admin and counsellor Add/Edit Course forms include optional Total Hours; the course table also displays and searches this value.
- Only positive whole hours are accepted. Empty input clears the override without changing course duration or fees.
- Explicit course hours take priority when rendering both new and already-issued certificates. Updating 120 to 160 changes the next certificate view to 160 Hours.
- When Total Hours is empty, the existing weekly formula applies: 8 hours per week, 4 weeks per month. Historical certificate/snapshot duration is retained for this fallback when available.
- If the historical course and duration are both unavailable, an originally verified positive saved hour total remains a last-resort fallback rather than fabricating a new value.
- Existing issue dates, completion records, report snapshots and saved certificate audit fields are not rewritten when course hours change.

## QA Coverage

- Clean-branch results: full backend suite passed (230 tests, 2 database-specific skips); isolated MySQL suite passed (34 tests).
- Desktop/mobile browser checks and a fresh frontend production build passed. Existing PDF eval and bundle-size warnings remain.
- Course API create/list/update/clear for admin and counsellor.
- Rejection of zero, negative, fractional, invalid and excessive values without overwriting valid existing hours.
- Certificate PDF text checks for 120, 160 and 200 Hours on an already-issued certificate.
- New certificate publication with explicit hours and with weekly fallback.
- Deleted/unrelated course handling and preservation of certificate dates and snapshots.
- Admin/counsellor browser add/edit/clear flows at 1440px and 390px using mocked records; no real student writes.
- Fresh frontend build and migration consistency checks.

## Data and Review Safety

- Migration 0097 adds one nullable column. It does not backfill or overwrite existing course/student/certificate rows.
- A complete local backup was taken before migration. Counts across 76 models, all original course fields and aggregate fee totals were verified unchanged afterward.
- This branch includes the already-QA-approved prerequisite commits from PR #33 because `qa` has not merged them yet; migration 0097 depends on migration 0096.
- Production-domain changes from `main`, local environments, database backups, generated files and dependency folders are excluded.
- This PR targets `qa` only. Production deployment and migrations require separate approval and a verified database backup.

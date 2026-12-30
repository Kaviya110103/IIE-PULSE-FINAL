# Production Source Promotion

## Verified Source

- QA source commit: `c79d9a5` (PR #33).
- Successful QA run: https://github.com/Kaviya110103/IIE-PULSE-FINAL/actions/runs/52659650729
- The tested application changes and CI correction were applied to the current `main` baseline without copying local environment files or generated builds.
- PR #33 was still open when promotion was requested. This source promotion does not merge or close that QA PR.

## Production Targets

- Website: `https://iiepulse.indrainstitute.com`
- Frontend API: `https://iiepulse.indrainstitute.com/api`
- Mobile production API: `https://iiepulse.indrainstitute.com/api/`
- Existing production frontend environment, backend HTTPS defaults and mobile release configuration are preserved from `main`.
- Production-mode environment resolution, frontend build, Django system checks and migration consistency were verified locally. Application source matches the successful QA source.

## Deployment Gate

This promotion updates source control only. It does not deploy the live server, apply production migrations or modify production records.

1. Take and verify a complete production database backup before migration.
2. Review the pending migration plan. This update introduces additive migrations 0094-0096 for installments, student pause history and payment-review audit records.
3. Validate migration and restart on an isolated database copy, comparing existing student, attendance, session and fee records before and after.
4. Preserve the server's production database credentials and environment. Never copy a local database or local `.env` to the server.
5. Deploy only after the database-copy checks pass; compare data integrity and fee totals again after deployment.

See `qa/fee-hold-assessment-review.md` for feature behavior, Undo safeguards and local QA coverage.

## Course Total Hours Follow-Up

- PR #34 was merged into `qa` as `4397676`; the tested source commit is `cb164f9`.
- Successful QA run: https://github.com/Kaviya110103/IIE-PULSE-FINAL/actions/runs/52736546068
- The Total Hours update is promoted on top of the existing production baseline, with the production domain and mobile configuration unchanged.
- Migration 0097 adds the nullable course Total Hours field. Review all pending migrations and take a verified full database backup before any live migration.
- Configured course hours apply to new and existing certificate views; empty hours use the weekly fallback without rewriting historical certificate records.
- This follow-up is a source-control promotion only; no live deployment, production migration or production data update was performed.

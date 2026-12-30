# Fee, Student Hold and Assessment QA

## Scope

- Whole-rupee, editable installment splits after registration, with three planned payments and a fourth reserved for the remaining balance; existing plans remain compatible.
- Fee threshold enforcement, persistent per-installment due dates, sequential admin approvals and detailed fee records in completion reports.
- Admin Undo for approved/rejected payment requests, returning them to Pending with accounting reversal and a retained audit trail.
- Staff Hold/Long Leave and manual reactivation, per student and batch; admin status records include the staff reason.
- Full-page staff batch sessions/students views; attendance remains a modal and previous trainers remain read-only.
- Certificate title above the course name; existing issued duration/hours remain preserved.
- Staff test/quiz availability lasts 48 hours, including legacy short start/end schedules. Future scheduled dates remain supported. Attempt timers are independent of availability.

## Verification

- Full backend regression suite: 216 tests ran successfully on SQLite, with 2 database-specific skips.
- Isolated MySQL: 61 fee, schedule, review-undo, student-pause and parallel-course/assessment tests passed.
- Frontend installment calculations: 6 tests passed.
- Fresh frontend dependency install and production build passed. Existing PDF-library eval and bundle-size warnings remain.
- Migration consistency check passed with no ungenerated model changes.
- Browser checks passed at 1440px and 390px using isolated contexts and mocked records, with no real student writes.
- Browser scenarios cover Hold/Unhold/Long Leave, staff page navigation and read-only access, payment Undo/cancel/error handling, and assessment expiry display.
- Assessment boundary tests cover availability at 47:59:59, expiry at 48:00:00, submission after legacy short windows, and unchanged assignments retaining their original timestamp.
- An outdated manual-publish test now asserts the already-retired endpoint remains disabled and sends no push notification. No publishing behavior was changed.
- CI regression tests explicitly disable HTTPS redirects and secure-only cookies for their HTTP test client. Production defaults in `.env.example` and Django settings remain unchanged.

## Migration and Deployment Safety

This is a QA review, not a production deployment.

- Migrations 0094-0096 add nullable fee fields, pause history and payment review audit storage. They contain no student/attendance/session reset or recovery operations.
- Back up the target database before applying migrations; never copy the local database or local environment files to production.
- A full local backup was taken before migration 0096. Existing counts across 75 models and aggregate fee totals were unchanged after migration.
- Undo preserves original transactions as voided audit records. Reports and new bills exclude those voided transactions; previously downloaded bills cannot be changed.
- Historical approvals are reversible only when the original payment transaction can be uniquely verified. Ambiguous records require manual review; no guessed accounting changes are made.
- Later approved installments must be undone first, and another Pending request must be resolved before a review can be undone.
- Hold/Long Leave does not reset attendance, session completion, fees or historical progress. Long Leave reactivation is manual.
- Production database, services and domains have not been changed as part of this QA preparation.

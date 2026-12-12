# Student mobile push notifications

Apply Django migrations before enabling push registration. Build a new native
Android/iOS app after adding `expo-notifications`; Expo Go cannot receive remote
push notifications on Android. Configure the EAS project's FCM v1 credentials
for Android (and APNs credentials for iOS) before testing on a real device.

Batch-ending reminders are sent by this idempotent daily command:

```sh
python manage.py send_student_batch_reminders
```

Run it once each day in the deployment environment, for example with a VPS
cron job or a separate Railway cron service. The job should run after the
local date changes. It sends the 10-day and 4-day reminders only on those
dates; restarting or rerunning the job does not repeat a sent milestone.

All other student pushes are triggered by their successful API actions.

Public Skillset unlock reminders require a recurring server job. Run this
command every minute (or every 5 minutes if a small delay is acceptable):

```sh
python manage.py send_public_practice_unlocks
```

It sends one push after a public learner's 12-hour, 30-question lock expires.
The job is safe to rerun; it skips windows already notified and users without
a registered push token. Run migrations before enabling the job.

Practice Your Skillset is a continuous question stream. Publishing an admin
CSV bank makes its questions available immediately and queues a push to
enrolled students and public users. Remove the former `publish_daily_practice`
cron entry from deployment; there is no timed challenge release.

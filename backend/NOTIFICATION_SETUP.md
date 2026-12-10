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

Daily Practice Your Skillset challenges require this command at **10:00 Asia/Kolkata**:

```sh
python manage.py publish_daily_practice
```

For a VPS with the server clock set to Asia/Kolkata, use cron `0 10 * * *`.
If the server uses UTC, use `30 4 * * *`. Run the command from the deployed
backend directory with its virtual environment. It is safe to retry: each
challenge/device push is recorded only after Expo accepts the ticket. Students
who register a device after publication receive that day's challenge push on
registration. A first challenge can be created on first login before 10:00.

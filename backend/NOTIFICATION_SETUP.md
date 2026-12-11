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

Practice Your Skillset is one continuous question stream. Admin CSV uploads
make questions available immediately and queue a push for registered students
and public users. Remove any old `publish_daily_practice` cron entry; it no
longer publishes challenges.

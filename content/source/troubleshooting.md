=== app-will-not-load
title: The app does not load
updated: 2026-07-14
---
## Try these first

1. Close the app fully and open it again.
2. Switch between Wi-Fi and mobile data.
3. Install the latest version from your app store.

## Still not loading

Check status.rosterwren.example for a current outage. If there is none, sign out, restart the phone and sign in again.

## In a browser

Clear the site data for app.rosterwren.example and turn off extensions that block scripts.

=== push-notifications-missing
title: Push notifications do not arrive
updated: 2026-08-03
---
## Check the phone

1. Allow notifications for Rosterwren in the phone's settings.
2. Turn off battery saving for the app.
3. Check that a focus or do-not-disturb mode is not on.

## Check the app

Open Profile > Notifications and make sure Push is ticked. Quiet hours also hold notifications back.

## Send a test

Select Send test notification at the bottom of the page. If the test arrives, the phone is set up correctly.

=== text-messages-missing
title: Text messages do not arrive
updated: 2026-06-24
---
## Common causes

- The mobile number is not confirmed. Open Profile > Notifications and confirm it.
- The number has no country code.
- The workspace has reached its monthly spending cap for texts.
- Someone replied STOP to one of our messages. Reply START to get them again.

## If none of these apply

Your carrier may be filtering the messages. Send support the number and the time of a missing message.

=== invitation-missing
title: The invitation email did not arrive
updated: 2026-04-10
---
## Look for it

Check the spam folder for a message from no-reply@rosterwren.example. Company mail systems may hold it back; ask your IT team to allow that address.

## Send it again

A manager can open People > Pending and choose Send again, or copy the invitation link and send it another way.

=== cannot-clock-in
title: You cannot clock in
updated: 2026-08-14
---
## What the message means

| Message | Reason | Fix |
|---|---|---|
| Too far away | You are outside the geofence | Move closer or ask your manager to add the time |
| Too early | The shift has not opened yet | Wait until {{ clock.early_minutes }} minutes before the start |
| No shift today | No published shift for you | Ask your manager to publish or add one |
| Location is off | The app cannot read your location | Allow location access while using the app |

## Location is wrong

Indoors the phone may be off by more than 100 meters. Go near a window, turn Wi-Fi on and try again.

=== calendar-not-updating
title: Your calendar shows old shifts
updated: 2026-04-24
---
## Wait for the next refresh

The feed is refreshed every {{ api.calendar_refresh_hours }} hours, and some calendar apps check only once a day.

## Force an update

Remove the calendar and add the link again. If you selected Reset link, the old link has stopped working and you need the new one.

=== csv-import-errors
title: Errors when you import a CSV file
updated: 2026-08-07
---
## Messages

| Message | Cause | Fix |
|---|---|---|
| Missing column | The header row lacks first_name or last_name | Add the column |
| Row has no contact | Neither email nor mobile is filled in | Fill in one of them |
| Unknown location | The name does not match a location | Use the exact name from Settings |
| File too large | More than {{ api.import_rows }} rows | Split the file |

## Strange characters

Save the file as CSV UTF-8. Other encodings turn accented letters into symbols.

=== schedule-not-visible
title: Staff cannot see the schedule
updated: 2026-05-18
---
## Check that it is published

Shifts with a dashed outline are drafts, and staff cannot see them. Select Publish.

## Check the location

A person sees only the locations ticked in their profile.

## Check the week

The app opens on the current week. Swipe left for the next one.

=== slow-schedule
title: The schedule is slow
updated: 2026-03-05
---
## Show less at once

Filter by position or location. A week with more than 200 people takes longer to draw.

## Check your browser

Update the browser and close other heavy tabs. If the schedule is slow for everyone, look at status.rosterwren.example.

=== wrong-hours
title: The hours on a timesheet are wrong
updated: 2026-07-30
---
## Rounding and breaks

Compare the exact time with the rounded time on the entry. Automatic breaks may have been taken off as well.

## Night shifts

A shift that passes midnight counts toward the day it started. Holiday pay is the exception: it follows the calendar day.

## Correct it

Ask a manager to edit the entry. If the pay period is already approved, it has to be reopened first.

=== wrong-time-zone
title: Shifts show at the wrong time
updated: 2026-02-20
---
## Shifts follow the location

Shift times are always shown in the time zone of the location, not of your phone.

## Fix the location

Open Settings > Locations, choose the location and correct the time zone. Existing shifts keep their clock time, so a 09:00 shift stays at 09:00.

=== kiosk-offline
title: The kiosk says it is offline
updated: 2026-06-15
---
## Keep using it

The kiosk still accepts PINs while it is offline and sends the entries later.

## Reconnect

1. Check the tablet's Wi-Fi.
2. Leave kiosk mode and start it again.
3. Update the app if there is a new version.

## Do not reinstall

Reinstalling the app while entries are waiting deletes them.

=== error-codes
title: Error codes in the app
updated: 2026-08-28
---
## List of codes

| Code | Meaning | What to do |
|---|---|---|
| RW-101 | Your session has ended | Sign in again |
| RW-204 | Someone else is editing the same shift | Wait a moment and reload |
| RW-310 | The staff limit of the plan is reached | Deactivate someone or change plan |
| RW-415 | The workspace is read-only | The owner needs to update the payment method |
| RW-502 | We could not reach the server | Check your connection and the status page |

## Other codes

Send support the code and the time it appeared.

=== sign-in-loop
title: Sign-in keeps sending you back to the start
updated: 2026-05-07
---
## Allow cookies

Sign-in needs cookies for rosterwren.example. Allow them, then close and reopen the browser.

## Check the clock

A device clock that is several minutes off makes sign-in fail. Set the time automatically.

## Single sign-on

If your company uses single sign-on, start from your company's login page instead of ours.

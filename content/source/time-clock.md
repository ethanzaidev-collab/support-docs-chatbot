=== set-up-time-clock
title: Set up the time clock
updated: 2026-07-10
---
## Choose how people clock in

Open Settings > Locations > Time clock and pick one or both:

- Mobile app: each person clocks in on their own phone.
- Kiosk: everyone uses one shared tablet and a personal PIN.

## Test it

Add a short shift for yourself, clock in and out, and check that it shows up under Timesheets.

=== geofencing
title: Limit clock-in to your workplace
updated: 2026-08-14
---
## How it works

With a geofence, people can clock in on their phone only when they are close to the location.

## Set the distance

The default radius is {{ clock.geofence_default }}. You can set anything from {{ clock.geofence_min }} to {{ clock.geofence_max }} under Settings > Locations > Time clock.

## If someone is outside

The app shows how far away they are and does not let them clock in. A manager can add the time by hand.

=== early-and-late
title: Rules for clocking in early or late
updated: 2026-06-19
---
## Early

People can clock in up to {{ clock.early_minutes }} minutes before the shift starts. Managers can change this for each location.

## Late

Nobody is blocked from clocking in late. The timesheet marks the entry, and the manager gets a notification if someone is more than 15 minutes late.

## No shift planned

By default a person without a planned shift cannot clock in. Turn on Allow unscheduled clock-in to change that.

=== missed-punches
title: Fix a missed clock-in or clock-out
updated: 2026-07-30
---
## Staff

Open the shift in the app, select Report missing time and enter when you started or stopped. Your manager approves it.

## Managers

Open Timesheets, choose the day and add or correct the time. You can edit entries up to {{ clock.edit_window_days }} days back. Every edit keeps the original time.

## Forgotten clock-outs

If someone forgets to clock out, we clock them out after {{ clock.auto_clock_out_hours }} hours and mark the entry for review.

=== approve-timesheets
title: Approve timesheets
updated: 2026-05-15
---
## Approve

1. Open Timesheets and choose the pay period.
2. Check the entries marked in amber.
3. Select Approve for one person, or Approve all.

## After approval

Approved timesheets are locked. To change one, select Reopen, correct it and approve it again. Staff get an email when their timesheet is approved.

=== offline-clock-in
title: Clock in without an internet connection
updated: 2026-04-14
---
## On a phone

You can clock in and out without a connection. The app stores the time and sends it when you are online again.

## How long it is stored

Offline entries are stored for up to {{ clock.offline_hours }} hours. Open the app with a connection before then, or the entries are lost and your manager has to add them by hand.

## Checks

Offline entries are marked on the timesheet, together with the time they were sent.

=== kiosk-mode
title: Use a tablet as a shared time clock
updated: 2026-08-20
---
## Set up a kiosk

1. Install the app on a tablet and sign in as a manager.
2. Select More > Start kiosk.
3. Choose the location. The tablet now shows only the clock-in screen.

## PINs

Each person has a {{ clock.pin_digits }}-digit PIN, shown under Profile > Kiosk PIN. Managers can reset a PIN under People.

## Leave kiosk mode

Hold the logo for five seconds and enter the password of the manager who started the kiosk.

=== rounding
title: Round clock-in times
updated: 2026-03-12
---
## Options

Under Settings > Labor rules > Rounding you can round to the nearest 5, 10 or 15 minutes, or not at all. No rounding is the default.

## What is stored

The exact time is always kept and shown next to the rounded one. Rules on rounding differ between countries, so check what applies to you.

=== breaks
title: Track paid and unpaid breaks
updated: 2026-05-04
---
## Set break rules

Open Settings > Labor rules > Breaks. Enter how long a shift must be before a break is added, how long the break is and whether it is paid.

## Record breaks

Staff select Start break and End break in the app or on the kiosk. If you turn on Automatic breaks, unpaid breaks are taken off without anyone pressing a button.

=== export-timesheets
title: Export timesheets
updated: 2026-06-02
---
## Export

1. Open Timesheets and choose the pay period.
2. Select Export and pick CSV or PDF.
3. Choose whether to include breaks, notes and pay rates.

Only approved entries are exported unless you tick Include unapproved.

=== first-schedule
title: Build your first schedule
updated: 2026-06-10
---
## Add shifts

1. Open Schedule and choose a week.
2. Select an empty cell in a person's row.
3. Enter the start time, end time and position, then select Add.

## Draft and published

New shifts are drafts, shown with a dashed outline. Staff cannot see a draft. Select Publish when the week is ready.

## Limits

A single shift can last up to {{ scheduling.max_shift_hours }} hours. For anything longer, create two shifts.

=== copy-a-week
title: Copy last week's schedule
updated: 2026-04-22
---
## Copy a week

1. Open the week you want to copy.
2. Select Tools > Copy week.
3. Choose the target week and select Copy.

The copy is a draft. People who are on time off that week are left out, and their shifts are added as open shifts.

=== shift-templates
title: Save shifts as templates
updated: 2026-05-13
---
## Save a template

Right-click a shift and choose Save as template. The template keeps the times, position, break and notes, but not the person.

## Use a template

Drag a template from the side panel onto a day. You can keep up to {{ scheduling.templates_max }} templates per location.

=== publish-schedule
title: Publish and change a schedule
updated: 2026-08-06
---
## Publish

Select Publish and choose who should be told: everyone, or only people whose shifts changed.

## Change a published schedule

Edit the shift and select Publish changes. The person gets a notification with the old and the new time.

## Take back a published week

Select Tools > Unpublish week. The shifts become drafts again and disappear from the app. We do not send a notification for this, so tell your team yourself.

=== open-shifts
title: Offer open shifts to your team
updated: 2026-07-02
---
## Create an open shift

Add a shift in the Open shifts row at the top of the schedule. Set how many people you need.

## Who can take it

Only people with the right position, at that location, who are free at that time can see it. You decide whether the first person gets it or you approve each request.

=== shift-swaps
title: Swap a shift with a coworker
updated: 2026-08-31
---
## Ask for a swap

1. Open the shift in the app and select Swap or give away.
2. Choose one or more coworkers.
3. Add a message and select Send.

## When a request runs out

A request expires after {{ scheduling.swap_expiry_hours }} hours, or {{ scheduling.swap_cutoff_hours }} hours before the shift starts, whichever comes first.

## Manager approval

Your manager may have to approve the swap. Until they do, the shift is still yours.

## Turn swaps off

Managers can switch swaps off for a location under Settings > Locations > Shift swaps.

=== availability
title: Set your availability
updated: 2026-03-17
---
## Set regular availability

Open Profile > Availability and mark the hours you prefer, can work or cannot work for each day of the week.

## Change one date

Select the date in the calendar and set different hours. This does not change your regular week.

## What managers see

A manager gets a warning when placing you on a shift outside your availability. The warning does not block the shift.

=== request-time-off
title: Request time off
updated: 2026-06-26
---
## Send a request

1. Open the app and choose Time off.
2. Select the dates and the type, such as vacation or unpaid leave.
3. Add a note if you want and select Send.

## Notice

Unless your manager has set something else, requests need {{ scheduling.timeoff_notice_days }} days' notice. Sick leave can be entered on the same day.

## After you send it

You get a notification when the request is approved or declined. Approved time off blocks the days in the schedule.

=== time-off-balances
title: Track time off balances
updated: 2026-02-25
format: html
---
## Turn on balances

Managers can turn on balances under Settings > Time off. Choose how many days people earn and when the year starts.

## Carry days over

Set how many unused days move to the next year. The default is none.

## Correct a balance

Open the person's profile, choose Time off and select Adjust. Every adjustment is kept with the name of the manager who made it.

=== overtime-alerts
title: Get a warning before overtime
updated: 2026-07-27
---
## Set the limits

On the Team and Business plans, open Settings > Labor rules and enter the daily and weekly hours after which overtime begins.

## Where the warning appears

A person's weekly total turns amber within 2 hours of the limit and red above it. You can still publish the schedule.

## People at several locations

Hours are added up across all locations before the limit is checked.

=== double-booking
title: Double bookings and other conflicts
updated: 2026-05-22
---
## What counts as a conflict

Rosterwren warns you when a shift overlaps another shift, falls on approved time off or leaves less rest between shifts than your labor rules require.

## Overlapping shifts

Overlapping shifts at the same location are blocked. Overlapping shifts at two locations only give a warning, because some people cover two sites close to each other.

=== labor-budget
title: Set a labor budget
updated: 2026-04-09
---
## Set a budget

On the Team and Business plans, open Schedule, select Budget and enter an amount or a share of expected sales for the week.

## Read the budget bar

The bar above the schedule shows planned cost against the budget. Pay rates have to be filled in for each person, otherwise their shifts count as zero.

=== print-schedule
title: Print or save the schedule as a PDF
updated: 2026-01-20
---
## Print

Open the week, select Tools > Print and choose Letter or A4. Landscape fits up to 25 people per page.

## Save as PDF

In the print window, choose Save as PDF as the printer.

=== public-holidays
title: Add public holidays
updated: 2026-03-02
---
## Load a holiday calendar

Open Settings > Locations > Holidays and choose a country and region. The holidays appear in the schedule as a shaded column.

## Holiday pay

Enter a pay multiplier for each holiday, for example 1.5. Timesheets use it for hours worked between midnight and midnight on that day.

=== required-certificates
title: Require certificates for a position
updated: 2026-06-08
---
## Add a certificate

Open Settings > Positions, choose a position and select Require certificate. Enter a name such as Food safety or First aid.

## Expiry dates

Enter an expiry date in each person's profile. We remind them and their manager 30 days before it expires. After that date the person cannot be scheduled in that position.

=== shift-notes
title: Add notes and tasks to a shift
updated: 2026-02-11
---
## Add a note

Open the shift and type under Notes. The person sees it in the app and in the calendar feed.

## Add a task list

Select Add tasks and enter one task per line. Staff tick them off during the shift, and the manager sees who did what and when.

=== schedule-history
title: Look up an old schedule
updated: 2026-05-29
---
## How far back you can go

Schedules from the last {{ scheduling.history_months }} months can be opened in the app. Older ones are available as an export under Reports > Archive.

## Who changed what

Open a shift and select History to see each change, when it was made and by whom.

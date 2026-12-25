=== support-hours
title: When and how to reach support
updated: 2026-09-17
---
## Hours

Support is open Monday to Friday, {{ policy.support_open }} to {{ policy.support_close }} UTC. Business plan customers can also use chat on Saturday and Sunday, {{ policy.weekend_open }} to {{ policy.weekend_close }} UTC.

## How fast we reply

| Plan | First reply within |
|---|---|
| Starter | {{ plans.starter.reply }} |
| Team | {{ plans.team.reply }} |
| Business | {{ plans.business.reply }} |

## How to reach us

Use the chat in the corner of any page or write to {{ brand.support_email }}. We do not offer phone support.

=== uptime-commitment
title: Uptime commitment and service credits
updated: 2026-06-12
---
## Our commitment

On the Business plan we commit to {{ policy.uptime }} uptime in each calendar month. Planned maintenance that we announce at least 3 days ahead does not count.

## Service credits

| Uptime in the month | Credit on that month's fee |
|---|---|
| Below {{ policy.uptime }} | {{ policy.credit_low }} |
| Below {{ policy.credit_high_threshold }} | {{ policy.credit_high }} |

## Claim a credit

Write to support within {{ policy.credit_claim_days }} days after the end of the month. Credits are taken off the next invoice and are not paid out.

=== data-retention
title: How long we keep your data
updated: 2026-09-21
---
## While you are a customer

Timesheets are kept for {{ policy.timesheet_years }} years. The audit log goes back {{ policy.audit_team_months }} months on the Team plan and {{ policy.audit_business_months }} months on the Business plan.

## After you leave

The workspace and everything in it is deleted {{ policy.deletion_days }} days after the subscription ends. Backups that still hold a copy are overwritten within a further {{ policy.backup_days }} days.

## Delete sooner

The owner can ask for immediate deletion under Settings > Workspace > Delete workspace. This cannot be undone.

=== export-your-data
title: Export all your data
updated: 2026-05-20
---
## Create an export

1. Open Settings > Workspace and select Export data.
2. Choose which parts you want.
3. We email the owner a download link when it is ready, usually within an hour.

## What is in it

People, schedules, timesheets and time off as CSV files. Files that staff attached are included in their original format. The link works for 7 days.

=== security-overview
title: How we protect your data
updated: 2026-07-01
---
## Encryption

Data is encrypted in transit with TLS 1.2 or newer and at rest with AES-256.

## Access by our staff

Support staff can open your workspace only after you allow it, and every visit is written to your audit log.

## Report a vulnerability

Write to security@rosterwren.example. We confirm that we have received a report within 2 business days.

=== where-data-is-stored
title: Where your data is stored
updated: 2026-07-01
---
## Regions

You choose the region when you create the workspace: United States, European Union or Singapore.

## Move to another region

The region cannot be changed later by you. Business plan customers can ask support to move a workspace, which takes about two weeks and is done on a weekend.

=== personal-data-requests
title: Requests about personal data
updated: 2026-04-07
---
## Ask for a copy or deletion

Staff should ask their employer first, because the employer decides what is stored. If you write to privacy@rosterwren.example, we pass the request on and tell you that we did.

## How long it takes

We help the employer answer within {{ policy.export_request_days }} days of the request.

=== backups-and-restore
title: Backups and restoring deleted items
updated: 2026-06-29
---
## Restore something yourself

Deleted shifts, people and templates stay under Settings > Workspace > Recently deleted for 30 days. Select Restore to bring them back.

## Restore a whole workspace

We make a backup every night and keep it for {{ policy.backup_days }} days. Restoring a full workspace from a backup costs {{ policy.restore_price }} and takes up to 2 business days. Contact support with the date you want to go back to.

=== supported-devices
title: Supported phones and browsers
updated: 2026-10-01
---
## Phones and tablets

The app needs iOS {{ policy.ios }} or later, or Android {{ policy.android }} or later.

## Browsers

We support the two latest versions of Chrome, Edge, Firefox and Safari. Other browsers may work but are not tested.

=== acceptable-use
title: Acceptable use
updated: 2026-01-15
---
## What is not allowed

You may not use Rosterwren to send advertising by text message, to store health records or to track people outside working hours.

## Shared accounts

Each person needs their own account. Sharing one sign-in between several people is not allowed, except for the kiosk.

## What we do

We write to the owner first. If the problem continues we may suspend the workspace.

=== api-versions
title: How we change the API
updated: 2026-03-19
---
## Versions

The version is part of the address, for example /v2/. New fields can be added at any time, so ignore fields you do not know.

## Retiring a version

We announce the end of a version at least {{ api.deprecation_months }} months ahead by email and in the developer changelog.

=== accessibility
title: Accessibility
updated: 2026-05-08
---
## What we aim for

We aim to meet WCAG 2.2 level AA in the web app. The app works with a keyboard alone and with common screen readers.

## Known gaps

Dragging shifts has no full keyboard equivalent yet. You can edit the same shift in the form instead.

## Tell us

Write to accessibility@rosterwren.example if something blocks you.

=== closing-your-account-2024
title: Closing your account
updated: 2024-09-30
contradicts: cancel-subscription
---
## Before you close

Export your schedules and timesheets under Settings > Workspace.

## What we delete

We delete the workspace 60 days after the subscription ends.

## Change your mind

Sign in as the owner before that date and choose a plan.

=== texting-your-team-2024
title: Texting your team
updated: 2024-11-04
contradicts: text-message-allowance
---
## When we send texts

People who confirm their number get a text when a schedule is published or a shift changes.

## How many texts you get

The Team plan includes 500 texts per month.

## Replies

Replies to our texts are not read by anyone. Ask your team to use the app.

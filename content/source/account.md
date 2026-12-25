=== create-workspace
title: Create your workspace
updated: 2026-04-02
---
A workspace holds your locations, people and schedules. Most businesses need only one.

## Set it up

1. Go to app.rosterwren.example and select Start free trial.
2. Enter your work email and a business name.
3. Choose your time zone and the day your week starts on.
4. Add your first location.

## Pick the right time zone

Each location has its own time zone. The workspace time zone is only used for reports that cover several locations.

=== invite-staff
title: Invite your staff
updated: 2026-07-15
---
## Send invitations

1. Open People and select Invite.
2. Enter names with an email address or mobile number.
3. Choose a role and a location, then select Send.

## How long an invitation is valid

An invitation link works for {{ account.invite_days }} days. If it has expired, open People, find the person under Pending and choose Send again.

## Invite many people at once

For more than about twenty people, import a spreadsheet instead. See Import staff from a CSV file.

=== roles-and-permissions
title: Roles and what they can do
updated: 2026-08-11
---
There are four roles. A person has one role per location.

## Role table

| Role | See own shifts | Build and publish schedules | Approve timesheets | See pay rates | Change settings |
|---|---|---|---|---|---|
| Staff | Yes | No | No | Own rate only | No |
| Shift lead | Yes | No | Yes | No | No |
| Manager | Yes | Yes | Yes | Yes | No |
| Owner | Yes | Yes | Yes | Yes | Yes |

## Change someone's role

Open People, choose the person, then Role. The change applies the next time they open the app.

## View-only managers

Turn on View only for a manager who should see schedules but not edit them, such as a bookkeeper. View-only managers do not count toward your staff limit.

=== change-email
title: Change the email address you sign in with
updated: 2026-03-09
---
## Change it yourself

Open your profile, choose Email and enter the new address. We send a confirmation link to the new address and a notice to the old one. The link works for {{ account.email_change_hours }} hours.

## If you no longer have the old address

You can still make the change while you are signed in. If you are signed out and cannot open the old mailbox, ask the owner of your workspace to update your address under People.

=== reset-password
title: Reset your password
updated: 2026-06-30
---
## Get a reset link

1. On the sign-in page, select Forgot password.
2. Enter the email address you sign in with.
3. Open the message and select Choose a new password.

The link works for {{ account.reset_minutes }} minutes and can be used once.

## Password rules

A password needs at least {{ account.password_min }} characters. We refuse passwords that appear in known data leaks.

## If you sign in with a mobile number

You have no password. Enter your number and we text you a code each time.

=== two-factor
title: Turn on two-factor authentication
updated: 2026-07-21
---
Two-factor authentication (2FA) asks for a code from your phone as well as your password.

## Turn it on

1. Open your profile and choose Security.
2. Select Turn on two-factor authentication.
3. Scan the QR code with an authenticator app and enter the code it shows.
4. Save the {{ account.recovery_codes }} recovery codes somewhere safe.

## Require it for managers

Owners can make it compulsory under Settings > Security > Require two-factor. People without it are asked to set it up at their next sign-in.

=== lost-2fa-device
title: You lost the phone you use for two-factor codes
updated: 2026-07-21
---
## Use a recovery code

On the code screen, select Use a recovery code and enter one of the codes you saved. Each code works once.

## If you have no recovery codes

Ask the workspace owner to open People, choose your name and select Reset two-factor. If you are the owner, contact support. We check your identity before we reset anything, and this can take 2 business days.

=== locked-account
title: Your account is locked
updated: 2026-05-19
---
## Why it happens

After {{ account.lock_attempts }} wrong passwords in a row we lock the account for {{ account.lock_minutes }} minutes. This protects you if somebody is guessing.

## Get back in

Wait {{ account.lock_minutes }} minutes, or reset your password. A reset unlocks the account at once.

## If it keeps happening

An old phone or tablet may still be trying a previous password. Open your profile, choose Security and select Sign out everywhere.

=== sign-in-sessions
title: How long you stay signed in
updated: 2026-01-27
---
## Session length

You stay signed in for {{ account.session_days }} days after you last used Rosterwren on that device.

## Sign out other devices

Open your profile, choose Security and select Sign out everywhere. This ends every session except the one you are using.

## Shared computers

On a shared computer, clear Keep me signed in on the sign-in page. The session then ends when the browser is closed.

=== single-sign-on
title: Single sign-on for your team
updated: 2026-08-25
---
## Which plan you need

Single sign-on (SSO) is part of the Business plan. It works with any identity provider that supports SAML 2.0 or OpenID Connect.

## What changes for your team

People sign in through your company's login page. Rosterwren passwords stop working for everyone on the domains you verify, except the owner, who keeps a password as a way back in.

## Set it up

See Connect your identity provider with SAML for the steps.

=== transfer-ownership
title: Transfer a workspace to a new owner
updated: 2026-04-28
---
## Before you start

The new owner must already be a manager in the workspace and must have two-factor authentication turned on.

## Transfer it

1. Open Settings > Workspace and select Transfer ownership.
2. Choose the new owner and enter your password.
3. The new owner accepts by email within {{ account.owner_transfer_hours }} hours.

You become a manager after the transfer. Only the new owner can undo it.

## If the owner has left the company

Contact support from an address on the same company domain. We ask for documents that show who is responsible for the business.

=== deactivate-staff
title: Deactivate someone who has left
updated: 2026-06-17
---
## Deactivate

1. Open People and choose the person.
2. Select Deactivate and pick their last day.

They lose access at the end of that day. Their future shifts become open shifts, and their past shifts and timesheets stay in your records.

## Bring someone back

Filter People by Deactivated, choose the person and select Reactivate. Their history is still there.

## Effect on your bill

A deactivated person no longer counts toward your staff limit from the next billing period.

=== several-locations
title: Work with several locations
updated: 2026-05-06
---
## Add a location

Open Settings > Locations and select Add location. Give it a name, an address and a time zone. The number of locations depends on your plan.

## Share staff between locations

Open a person's profile and tick each location they may work at. Their hours are added up across locations for overtime.

## Different rules per location

Break rules, holidays and time clock settings are set for each location. New locations copy the settings of your first one.

=== language-and-time-format
title: Change language and time format
updated: 2026-02-04
---
## Language

Each person picks a language under Profile > Preferences. The app is available in English, Spanish, French, German and Portuguese.

## 12-hour or 24-hour clock

The time format is also set under Profile > Preferences. It changes only what you see, not what others see.

=== notification-settings
title: Choose which notifications you get
updated: 2026-09-09
---
## Channels

| Event | Push | Email | Text |
|---|---|---|---|
| Schedule published | Yes | Yes | Yes |
| Shift changed | Yes | Yes | Yes |
| Shift swap request | Yes | Yes | No |
| Time off answered | Yes | Yes | No |
| Timesheet approved | No | Yes | No |

## Change yours

Open Profile > Notifications and tick what you want. Texts are off until you confirm your mobile number.

## Quiet hours

Set quiet hours to hold back push notifications and texts at night. Changes to a shift that starts within 12 hours are sent anyway.

=== duplicate-profiles
title: Merge two profiles of the same person
updated: 2026-03-24
---
## Why it happens

Someone was invited once by email and once by mobile number, so they have two profiles.

## Merge them

1. Open People and tick both profiles.
2. Select Merge.
3. Choose which contact details to keep.

Shifts, timesheets and time off are combined. A merge cannot be undone.

=== what-managers-can-see
title: What your manager can see about you
updated: 2026-01-13
---
## What they can see

Managers see your name, contact details, shifts, availability, time off and timesheets at the locations they manage.

## Your location

Rosterwren checks your location only at the moment you clock in or out. It does not follow you during a shift or after work.

## What they cannot see

Managers cannot see your password, your shifts for other employers or the reason for sick leave unless you type it in the note.

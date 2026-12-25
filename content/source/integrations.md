=== import-staff-csv
title: Import staff from a CSV file
updated: 2026-08-07
---
## Prepare the file

The file needs a header row with these columns:

| Column | Required | Example |
|---|---|---|
| first_name | Yes | Dana |
| last_name | Yes | Example |
| email | Email or mobile | dana@example.com |
| mobile | Email or mobile | +1 555 0100 |
| role | No | Staff |
| location | No | Harbor Street |

One file can hold up to {{ api.import_rows }} rows.

## Import it

1. Open People and select Import.
2. Choose the file and check the preview.
3. Select Import people.

Nobody is invited until you select Send invitations on the last screen.

=== payroll-export
title: Send hours to your payroll system
updated: 2026-07-17
---
## How it works

Rosterwren does not run payroll. It creates a CSV file with approved hours that you load into your payroll system.

## Columns in the file

| Column | Meaning |
|---|---|
| employee_id | The payroll number from the person's profile |
| regular_hours | Hours up to the overtime limit |
| overtime_hours | Hours above the limit |
| holiday_hours | Hours worked on a public holiday |
| rate | Hourly rate, if you tick Include pay rates |

## Create the file

Open Reports > Payroll, choose the pay period and select Export. Every person needs a payroll number, otherwise the row is left out and listed at the end.

=== calendar-feed
title: See your shifts in your own calendar
updated: 2026-04-24
---
## Subscribe

1. Open Profile > Calendar feed and select Copy link.
2. In your calendar app, add a calendar from a link and paste it.

## How often it updates

Calendar apps fetch the feed on their own schedule. We refresh the feed every {{ api.calendar_refresh_hours }} hours, so a changed shift can take a while to show. The Rosterwren app is always current.

## Keep the link private

Anyone with the link can see your shifts. Select Reset link if you shared it by mistake.

=== api-keys
title: Create an API key
updated: 2026-09-01
---
## Which plan you need

The API is available on the Team and Business plans. The Starter plan has no API access.

## Create a key

1. Open Settings > Developers and select New key.
2. Give it a name and choose read-only or read and write.
3. Copy the key. It is shown only once.

## Expiry

A key expires after {{ api.key_expiry_days }} days. We email the owner two weeks before. Delete a key at once if it may have leaked.

=== api-limits
title: API rate limits
updated: 2026-09-01
---
## Limits

| Plan | Requests per minute |
|---|---|
| Team | {{ api.team_rate }} |
| Business | {{ api.business_rate }} |

The limit applies to the whole workspace, not to each key.

## When you go over

The API answers with status 429 and a Retry-After header that says how many seconds to wait. Requests over the limit are not queued.

=== api-errors
title: API error codes
updated: 2026-07-06
---
## Codes

| Status | Meaning | What to do |
|---|---|---|
| 400 | A field is missing or has the wrong format | Read the message in the response body |
| 401 | The key is wrong, expired or deleted | Create a new key |
| 403 | The key is read-only or the plan has no API access | Use a key that can write, or change plan |
| 404 | The record does not exist in this workspace | Check the id |
| 409 | The record was changed by someone else | Load it again and repeat the change |
| 429 | Too many requests | Wait for the time in Retry-After |

## Server errors

For a status of 500 or higher, try again after a minute. If it continues, send support the value of the X-Request-Id header.

=== webhooks
title: Get webhooks when something changes
updated: 2026-08-18
---
## Set up a webhook

On the Team and Business plans, open Settings > Developers > Webhooks, enter an https address and choose the events, such as shift.published or timesheet.approved.

## Answer in time

Your server must answer with a 2xx status within {{ api.webhook_timeout_seconds }} seconds.

## Retries

If it does not, we try again {{ api.webhook_retries }} times over {{ api.webhook_retry_hours }} hours. After that the event is dropped and shown under Failed deliveries, where you can resend it.

=== verify-webhooks
title: Check that a webhook came from us
updated: 2026-08-18
---
## The signature

Each webhook has an X-Rosterwren-Signature header. It is an HMAC-SHA256 of the raw request body, made with the secret shown next to the webhook.

## Check it

1. Read the raw body before you parse it.
2. Compute the HMAC with your secret.
3. Compare it with the header using a constant-time comparison.

Reject requests whose timestamp is more than 5 minutes old.

=== chat-alerts
title: Send schedule alerts to a team chat
updated: 2026-05-25
---
## What you need

Your chat tool has to accept incoming webhooks. Most do, under a name such as incoming webhook or connector.

## Connect it

1. Create an incoming webhook in your chat tool and copy its address.
2. In Rosterwren, open Settings > Notifications > Team chat and paste it.
3. Choose which events to post and select Send test.

Messages contain names and shift times, never pay rates.

=== sales-import
title: Import sales figures for labor planning
updated: 2026-03-26
---
## Why import sales

With sales figures the budget bar can show labor cost as a share of sales.

## Import

Open Reports > Sales > Import and choose a CSV file with the columns date, location and amount. You can import again for the same dates; the new figures replace the old ones.

=== saml-setup
title: Connect your identity provider with SAML
updated: 2026-08-25
---
## Before you start

You need the Business plan, the owner role and access to your DNS settings.

## Steps

1. Open Settings > Security > Single sign-on and add your email domain.
2. Add the TXT record we show you to your DNS and select Verify.
3. Copy the sign-on address and entity ID into your identity provider.
4. Paste your provider's metadata address and select Test connection.
5. When the test works, switch on Require single sign-on.

## If the test fails

Check that the identity provider sends the email address as the NameID. A clock that is more than 3 minutes off also makes the test fail.

=== api-basics-2024
title: API basics
updated: 2024-08-06
contradicts: api-limits
---
## Authentication

Send your key in the Authorization header of every request.

## Limits

On the Team plan you can make 60 requests per minute.

## Formats

The API accepts and returns JSON. Dates are in ISO 8601 format and times are in UTC.

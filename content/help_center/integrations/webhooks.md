---
title: "Get webhooks when something changes"
category: integrations
audience: public
updated: 2026-08-18
---
## Set up a webhook

On the Team and Business plans, open Settings > Developers > Webhooks, enter an https address and choose the events, such as shift.published or timesheet.approved.

## Answer in time

Your server must answer with a 2xx status within 10 seconds.

## Retries

If it does not, we try again 6 times over 24 hours. After that the event is dropped and shown under Failed deliveries, where you can resend it.

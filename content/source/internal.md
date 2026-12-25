=== internal-refund-exceptions
title: "Internal: refund exceptions"
updated: 2026-09-14
audience: internal
---
## When you may make an exception

Agents may approve a refund up to {{ internal.refund_exception_days }} days after the charge if the customer never published a schedule, or if a bug on our side blocked them.

## Limit

Exceptions up to {{ internal.refund_exception_limit }} need no approval. Above that, ask the billing lead. Write the reason in the ticket.

=== internal-discount-authority
title: "Internal: who may give discounts"
updated: 2026-08-12
audience: internal
---
## Limits

Support agents may give up to {{ internal.discount_agent }} off for one year. Team leads may give up to {{ internal.discount_lead }}.

## Do not combine

A discount cannot be combined with the nonprofit rate. Never mention these limits to a customer.

=== internal-save-offer
title: "Internal: offer for customers who want to cancel"
updated: 2026-07-22
audience: internal
---
## The offer

If a customer on a monthly plan gives price as the reason, offer {{ internal.save_offer }}. One offer per workspace, ever.

## When not to offer it

Do not offer it to customers who have already asked for a refund or who had a chargeback.

=== internal-chargebacks
title: "Internal: chargeback handling"
updated: 2026-06-18
audience: internal
---
## Cost

Each chargeback costs us {{ internal.chargeback_fee }}, whatever the outcome.

## Steps

1. Write to the owner and ask what happened.
2. If they want the money back and are inside the refund period, refund and ask them to withdraw the chargeback.
3. Otherwise send the sign-in log and the invoices to the billing lead within 5 days.

=== internal-goodwill-texts
title: "Internal: goodwill text messages"
updated: 2026-05-30
audience: internal
---
## What you may give

After an incident that affected texts, agents may add {{ internal.goodwill_sms }} free texts to a workspace once per quarter.

## How

Open the admin console, choose the workspace and select Add allowance. Use the reason code GOODWILL.

=== internal-fraud-signals
title: "Internal: signs of a fake trial"
updated: 2026-08-29
audience: internal
---
## Signals

- More than {{ internal.fraud_seats }} invitations in the first hour.
- Only mobile numbers from one range and no email addresses.
- Text messages with links to other sites.

## What to do

Suspend texting for the workspace and pass it to the trust team. Do not tell the customer which signal was triggered.

=== internal-escalation
title: "Internal: when to page the on-call engineer"
updated: 2026-09-05
audience: internal
---
## Page right away

Page if publishing or clocking in fails for more than one workspace, or if three customers report the same error within {{ internal.escalation_minutes }} minutes.

## Do not page

A single slow workspace or a question about the API can wait for office hours.

=== internal-identity-check
title: "Internal: checking identity before a two-factor reset"
updated: 2026-07-21
audience: internal
---
## Questions to ask

Ask for the last four digits of the card on file, the month the workspace was created and the name of one location. Two correct answers are enough.

## If they fail

Refuse the reset and offer the ownership process with company documents. Log the attempt.

=== internal-workspace-access
title: "Internal: opening a customer's workspace"
updated: 2026-06-03
audience: internal
---
## Rules

Ask for permission in the ticket first. A visit ends by itself after {{ internal.impersonation_minutes }} minutes and is written to the customer's audit log.

## Never

Never change pay rates or approve timesheets for a customer.

=== internal-legal-requests
title: "Internal: requests from police or courts"
updated: 2026-04-15
audience: internal
---
## Do not answer yourself

Send the request to the legal team within {{ internal.legal_hold_hours }} hours. Do not confirm whether a person or a company is a customer.

=== internal-known-issues
title: "Internal: known issues and workarounds"
updated: 2026-10-05
audience: internal
---
## Copied weeks and certificates

Copy week ignores expired certificates. Workaround: run the conflict check by hand after copying. Fix planned, no date to share.

## Kiosk on older tablets

The kiosk freezes on some tablets with less than 3 GB of memory. Workaround: turn off the animated clock with the hidden setting kiosk.lowmem.

=== internal-roadmap
title: "Internal: what is coming next"
updated: 2026-10-08
audience: internal
---
## Payroll

Built-in payroll is planned for {{ internal.payroll_release }}, first in the United States. Do not promise a date to customers.

## Requests we decline

There are no plans for a desktop app or for appointment booking.

=== internal-outage-replies
title: "Internal: what to say during an outage"
updated: 2026-05-12
audience: internal
---
## First reply

Say that we know about the problem, link the status page and give no estimate until engineering has one.

## Credits

Do not bring up service credits yourself. If the customer is on the Business plan and asks, explain the public article on uptime.

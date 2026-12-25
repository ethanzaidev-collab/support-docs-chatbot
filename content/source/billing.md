=== plans-and-prices
title: Plans and prices
updated: 2026-10-02
---
Rosterwren has three plans. Every plan includes the schedule builder, the mobile app and the time clock.

## Compare the plans

| Plan | Monthly price | Annual price | Active staff included | Locations | Texts per month |
|---|---|---|---|---|---|
| Starter | {{ plans.starter.price }} | {{ plans.starter.annual }} | {{ plans.starter.staff }} | {{ plans.starter.locations }} | {{ plans.starter.sms }} |
| Team | {{ plans.team.price }} | {{ plans.team.annual }} | {{ plans.team.staff }} | {{ plans.team.locations }} | {{ plans.team.sms }} |
| Business | {{ plans.business.price }} | {{ plans.business.annual }} | {{ plans.business.staff }} | {{ plans.business.locations }} | {{ plans.business.sms }} |

Prices are per workspace, in US dollars, before tax.

## What only some plans have

- The API and webhooks need the Team or Business plan.
- Single sign-on and weekend support need the Business plan.
- Labor budgets and overtime alerts need the Team or Business plan.

## Who counts as active staff

Anyone who can sign in or be placed on a shift counts as active. Deactivated people do not count, and neither do managers who are invited as view-only.

=== free-trial
title: How the free trial works
updated: 2026-08-19
---
## Length of the trial

The free trial lasts {{ trial.days }} days and includes everything in the Team plan. You do not need a credit card to start it.

## Asking for more time

You can extend a trial once, by {{ trial.extension_days }} days. Open Settings > Billing and choose Extend trial before the trial ends.

## When the trial ends

If you have not picked a plan, the workspace becomes read-only. We keep your schedules for {{ trial.data_kept_days }} days after the trial ends, so you can still choose a plan and carry on where you stopped.

=== change-plan
title: Upgrade or downgrade your plan
updated: 2026-07-08
format: html
---
Only the workspace owner and billing admins can change the plan.

## Upgrade

1. Open Settings > Billing.
2. Choose Change plan and pick the larger plan.
3. Confirm the amount shown and select Upgrade now.

An upgrade starts right away. You pay the difference for the days left in the current billing period.

## Downgrade

A downgrade takes effect at the end of the current billing period, not immediately. Before it does, bring your staff and locations under the limits of the smaller plan. If you are still over a limit on that date, the downgrade is cancelled and we email the owner.

=== refunds-monthly
title: Refunds on monthly plans
updated: 2026-09-14
---
## How long you have

You can ask for a refund on a monthly plan within {{ refund.monthly_days }} days of the charge. The whole charge is refunded, not a part of it.

## How to ask

1. Open Settings > Billing > Payment history.
2. Find the charge and select Request refund.
3. Tell us in a sentence what went wrong.

Only the workspace owner or a billing admin can request a refund.

## When the money arrives

Refunds go back to the card that paid. They arrive in {{ refund.arrives }}, depending on your bank.

## What is not refunded

Text message overage and extra staff charges from earlier months are not refunded.

=== refunds-annual
title: Refunds on annual plans
updated: 2026-09-14
---
## How long you have

You can ask for a full refund of an annual payment within {{ refund.annual_days }} days of the charge. This covers the first annual payment and every renewal.

## After the refund period

After {{ refund.annual_days }} days an annual payment is not refunded in cash. If you cancel, the unused whole months are turned into account credit, which you can spend if you come back.

## How to ask

Open Settings > Billing > Payment history, find the annual charge and select Request refund. The money arrives in {{ refund.arrives }}.

=== switch-to-annual
title: Switch from monthly to annual billing
updated: 2026-06-23
---
## What you save

Paying once a year costs the same as ten monthly payments, so you get {{ plans.annual_free_months }} free. On the Team plan that is {{ plans.team.annual }} a year.

## How to switch

1. Open Settings > Billing.
2. Next to Billing period, choose Annual.
3. Confirm the payment.

The annual period starts on the day you switch. What is left of your current month is taken off the first annual payment.

## Going back to monthly

You can go back to monthly billing when the annual period ends. The change cannot be made in the middle of the year.

=== payment-methods
title: Payment methods we accept
updated: 2026-05-11
---
## Cards

We accept all major credit and debit cards on every plan.

## Bank transfer and invoices

You can pay by bank transfer if you are on an annual plan and the yearly total is {{ payments.invoice_threshold }} or more. We then send an invoice that is due in {{ payments.invoice_terms_days }} days.

## Change your card

Open Settings > Billing > Payment method and choose Replace card. The new card is used from the next charge. We do not accept cash, checks or cryptocurrency.

=== failed-payments
title: What happens when a payment fails
updated: 2026-08-27
---
## Automatic retries

When a card is declined we try it again {{ payments.retries }} times over {{ payments.retry_window_days }} days. We email the owner after every attempt.

## If every attempt fails

The workspace becomes read-only. Staff can still see their shifts, but nobody can publish a schedule or clock in. It stays read-only for {{ payments.readonly_days }} days and is then closed.

## Fix it

Open Settings > Billing > Payment method, replace the card and select Pay now. The workspace works again within a few minutes.

## Common reasons a card is declined

- The card has expired or was replaced.
- The bank blocks online or foreign payments. Ask the bank to allow the charge.
- The card has a spending limit below the plan price.

=== invoices-and-receipts
title: Find invoices and receipts
updated: 2026-04-16
---
## Download an invoice

Open Settings > Billing > Payment history and select Download next to a charge. Each invoice is a PDF.

## Send invoices to your accountant

Under Settings > Billing > Billing contacts, add up to five email addresses. Everyone on the list gets each new invoice on the day of the charge.

## Correct the company name or address

Change the details under Settings > Billing > Company details. New invoices use the new details. To have an old invoice reissued, contact support with the invoice number.

=== tax-and-vat
title: Sales tax and VAT
updated: 2026-03-30
---
## When tax is added

Prices are shown before tax. We add sales tax or VAT where the law requires it, based on the billing address.

## Add a VAT or tax ID

Enter the number under Settings > Billing > Company details. Once it is checked, reverse-charge VAT applies to later invoices. We cannot take VAT off invoices that were already paid.

## Tax-exempt organizations

Send your exemption certificate to support. We apply it to charges made after we have checked it.

=== extra-staff-charges
title: Going over your staff limit
updated: 2026-07-29
---
## The charge

Each active person above your plan's limit costs {{ plans.extra_staff }} a month. You have {{ plans.extra_staff_grace_days }} days to get back under the limit before the charge applies.

## Avoid the charge

- Deactivate people who have left. See Deactivate someone who has left.
- Move to a larger plan if you are over the limit every month.

## Seasonal teams

If you hire for a season, the extra charge is worked out each month, so you stop paying it in the month after your team shrinks.

=== text-message-allowance
title: Text message allowance and overage
updated: 2026-09-03
---
## What is included

| Plan | Texts included per month |
|---|---|
| Starter | {{ plans.starter.sms }} |
| Team | {{ plans.team.sms }} |
| Business | {{ plans.business.sms }} |

The allowance starts again on the first day of each billing period. Unused texts do not carry over.

## What extra texts cost

Texts above the allowance cost {{ sms_overage }} each and are added to the next invoice.

## Set a limit

Under Settings > Notifications > Text messages, set a monthly spending cap. When the cap is reached we send push notifications and email instead of texts.

=== cancel-subscription
title: Cancel your subscription
updated: 2026-09-21
---
## How to cancel

1. Open Settings > Billing.
2. Select Cancel subscription.
3. Choose a reason and confirm.

Only the workspace owner can cancel. Billing admins cannot.

## What happens next

You keep full access until the end of the period you have paid for. After that nobody can sign in except the owner, who can still export data.

## Your data

We delete the workspace {{ policy.deletion_days }} days after the subscription ends. Until then you can reactivate it with everything in place.

=== pause-subscription
title: Pause your subscription for the off-season
updated: 2026-05-27
---
## What a pause does

A paused workspace keeps all its data and costs {{ pause.price }} a month. Nobody can publish schedules or clock in while it is paused.

## How long you can pause

You can pause for {{ pause.min_months }} to {{ pause.max_months }} months in any calendar year.

## Start a pause

Open Settings > Billing and choose Pause subscription. The pause starts at the end of the current billing period. Pausing is only possible on monthly billing.

=== nonprofit-discount
title: Discount for nonprofits
updated: 2026-02-18
---
## The discount

Registered nonprofits get {{ nonprofit_discount }} off any plan, monthly or annual.

## How to apply

Send proof of your registration to {{ brand.support_email }} from the owner's email address. We reply within 3 business days. The discount starts with the next invoice and is not applied to past ones.

## Schools and public bodies

Schools, hospitals and government offices do not qualify for this discount.

=== billing-admins
title: Give someone access to billing
updated: 2026-06-05
---
## Add a billing admin

Open Settings > People, choose the person and turn on Billing admin. You can have up to three billing admins.

## What a billing admin can do

They can change the plan, replace the card, download invoices and request refunds. They cannot cancel the subscription, delete the workspace or transfer ownership.

=== annual-renewal
title: How annual plans renew
updated: 2026-08-04
---
## Renewal

An annual plan renews by itself on the anniversary of the first payment. We email the owner {{ payments.renewal_notice_days }} days before.

## Turn off renewal

Open Settings > Billing and switch off Renew automatically at any time before the renewal date. The plan then runs to its end and stops.

## If the price has changed

The reminder email states the price of the new period. A price change never affects a period you have already paid for.

=== annual-plans-guide-2024
title: Guide to annual plans
updated: 2024-03-12
contradicts: refunds-annual
---
## Why go annual

Annual plans suit teams that schedule all year. You pay once and get two months free.

## Refunds

An annual payment can be refunded within 14 days of the charge. After 14 days it cannot be refunded.

## Renewal

Annual plans renew automatically. You will get a reminder by email.

=== trial-questions-2024
title: Trial questions and answers
updated: 2024-05-20
contradicts: free-trial
---
## How long is the trial?

The free trial lasts 14 days. No credit card is needed.

## Can my whole team join?

Yes. Invite as many people as you like during the trial.

## Will I be charged at the end?

No. Nothing is charged unless you choose a plan.

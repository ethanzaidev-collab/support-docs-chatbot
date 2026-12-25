---
title: "Check that a webhook came from us"
category: integrations
audience: public
updated: 2026-08-18
---
## The signature

Each webhook has an X-Rosterwren-Signature header. It is an HMAC-SHA256 of the raw request body, made with the secret shown next to the webhook.

## Check it

1. Read the raw body before you parse it.
2. Compute the HMAC with your secret.
3. Compare it with the header using a constant-time comparison.

Reject requests whose timestamp is more than 5 minutes old.

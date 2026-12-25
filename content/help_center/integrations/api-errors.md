---
title: "API error codes"
category: integrations
audience: public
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

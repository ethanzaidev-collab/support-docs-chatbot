---
title: "API rate limits"
category: integrations
audience: public
updated: 2026-09-01
---
## Limits

| Plan | Requests per minute |
|---|---|
| Team | 120 |
| Business | 600 |

The limit applies to the whole workspace, not to each key.

## When you go over

The API answers with status 429 and a Retry-After header that says how many seconds to wait. Requests over the limit are not queued.

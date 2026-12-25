---
title: "Errors when you import a CSV file"
category: troubleshooting
audience: public
updated: 2026-08-07
---
## Messages

| Message | Cause | Fix |
|---|---|---|
| Missing column | The header row lacks first_name or last_name | Add the column |
| Row has no contact | Neither email nor mobile is filled in | Fill in one of them |
| Unknown location | The name does not match a location | Use the exact name from Settings |
| File too large | More than 2,000 rows | Split the file |

## Strange characters

Save the file as CSV UTF-8. Other encodings turn accented letters into symbols.

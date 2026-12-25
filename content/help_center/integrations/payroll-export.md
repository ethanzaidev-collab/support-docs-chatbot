---
title: "Send hours to your payroll system"
category: integrations
audience: public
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

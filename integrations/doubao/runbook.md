# Doubao scheduler runbook

This directory holds the `query` templates used when creating the scheduled
tasks through the Doubao `doubao-cron-scheduler` skill
(`create_cron_job`). The cron layer is Doubao-specific on purpose so the
skills themselves stay portable.

## Create

Follow `doubao-cron-scheduler/SKILL.md` strictly:

1. `get_current_time` to anchor the time in Asia/Shanghai.
2. Create each job with `schedule_type="rrule"` and the rule noted in the
   matching template file.
3. After creation, call `get_cron_job` and read back `next_trigger_time`;
   verify it against the intended date before reporting success.

| Job | Template | Suggested rule (CST) |
|---|---|---|
| PH weekly | `cron_ph_daily.md` | `FREQ=WEEKLY;BYDAY=MO;BYHOUR=8;BYMINUTE=0` |
| PH monthly | same, monthly | `FREQ=MONTHLY;BYMONTHDAY=1;BYHOUR=8;BYMINUTE=0` |
| YC batch | `cron_yc_quarterly.md` | 4 verified yearly instances around Demo Day |

## Disable / pause

`update_cron_job(..., enable=false)` keeps history; re-enable with `enable=true`.

## Outside Doubao

In Claude Code / Cursor / GitHub Actions, schedule the same Python commands
with ordinary cron; all required inputs are CLI flags, so no agent-specific
configuration is needed.

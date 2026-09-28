# Cron template — YC batch ingest around Demo Day (Doubao scheduler)

- title: VC sourcing — YC batch ingest
- schedule (CST): quarterly reminders; W ≈ Jan/Feb, S ≈ May/Jun, F ≈ Aug/Sep,
  X ≈ Nov/Dec. Exact Demo Day dates move yearly — verify on ycombinator.com
  before enabling each run; do not hard-code dates blindly.
- timezone: Asia/Shanghai
- pattern: `FREQ=YEARLY` with 4 RRULE instances once dates are confirmed.

## Query the scheduled task runs

在 Awesome-VC 项目目录执行：

1. 先确认目标批次已发布：`python skills/vc-yc-batch/scripts/fetch_batch.py
   --list-batches`；若批次文件尚不存在（404），回复"批次未发布"，不要当成空批次；
2. 运行 `python skills/vc-yc-batch/scripts/fetch_batch.py --batch <批次>`
   （先用 `--limit 20` 小批量试跑，成功后再全量），把全量公司写入候选池；
3. 汇总：公司数、跳过的 acquired/inactive 数、含 founder profile 的公司比例，
   按 tag 聚类输出前几个方向；
4. 对前 20 家（按 YC 列表顺序）运行 vc-company-enrich，并搜索
   `"<公司名>" (TechCrunch OR VentureBeat)`，命中则在候选记录打 press_buzz；
5. 没有新增也明确回复零项摘要，不发空消息。

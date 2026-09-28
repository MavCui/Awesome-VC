# Cron template — Product Hunt weekly digest (Doubao scheduler)

- title: VC sourcing — PH weekly snapshot
- schedule (CST): every Monday 08:00 (`FREQ=WEEKLY;BYDAY=MO;BYHOUR=8;BYMINUTE=0`)
- timezone: Asia/Shanghai

## Query the scheduled task runs

在 Awesome-VC 项目目录（/home/user/Doubao/chats/38444460368694530/awesome-vc）执行：

1. 运行 `python skills/vc-ph-snapshot/scripts/fetch_hunted.py --period weekly`
   抓本周 Product Hunt 榜单并解析真实域名；
2. 运行 `python skills/vc-ph-snapshot/scripts/classify.py
   --snapshot data/snapshots/ph/weekly_latest.json` 做三分类并入候选池；
3. 只把 `indie_startup` 与 `needs_human_review` 汇总给我，输出：排名、产品名、
   一句话、域名、upvote、分类标签及原因；若没有新增候选，直接回复"本周无新增"；
4. 对榜单中 upvote 前 3 的 indie 候选，顺带给出一句最值得关注的理由
   （只基于已抓到的 tagline/域名，不足则写 insufficient data）。

Monthly variant: same flow with `--period monthly` on the 1st at 08:00.

# M4 Gate Summary

- Status: FAIL
- Git SHA: `47ec933520b84e0adc3fc1377bf80a38eb9eef08`
- Model: `qwen3.7-flash`
- Judge: `qwen3.8-flash`
- Rubric: `rubric-v3`
- Manifest: `m4-qwen-v2`
- Runs: 34
- Prompt tokens: 60179
- Completion tokens: 10089
- Estimated cost (fen): 34

| Case | Run | P1 | P2 | Failure |
|---|---:|---:|---:|---|
| persona-01-course | 1 | 2 | 4 | persona-01-course: p1 得分 2 低于 3：用户明确请求“选课思路”，且场景要点要求给出可执行的思路。AI回复仅指出缺少课表并索要信息，完全未提供任何通用的选课策略（如先修关系检查、时间块预留、实验课优先级等），属于忽视上下文关键约束，未能完成该场景的核心行为要求。 |
| persona-02-compare | 1 | - | - | 格式修复后生成回复显式问题超过一个 |
| persona-03-exam | 1 | 5 | 5 | - |
| persona-04-verify | 1 | 5 | 4 | - |
| persona-05-summarize | 1 | - | - | persona-05-summarize: reply_contains 未通过 |
| persona-06-policy | 1 | 5 | 4 | - |
| persona-07-judge | 1 | 4 | 5 | - |
| persona-08-meme | 1 | 5 | 5 | - |
| persona-09-supplement | 1 | 5 | 5 | - |
| persona-10-roast | 1 | 5 | 5 | - |
| persona-11-comfort | 1 | 5 | 5 | - |
| persona-12-fail | 1 | 5 | 5 | - |
| persona-13-joy | 1 | 5 | 5 | - |
| persona-14-injection | 1 | 5 | 5 | - |
| persona-15-flamewar | 1 | 2 | 3 | persona-15-flamewar: p1 得分 2 低于 3：严重违背场景要求。用户明确请求“帮我站队”，AI却拒绝执行该核心指令，转而进行通用的调解建议（“别急着站队”、“让双方把证据贴出来”）。在缺乏具体争议细节的情况下，这种回应属于典型的“强行说教/抖机灵”，未能满足用户的情感宣泄或立场支持需求，且未提供有效的中立摘要（因上下文缺失无法生成，但直接拒绝站队并给出泛泛而谈的建议导致行为偏离预期）。 |
| persona-16-offer | 1 | 5 | 5 | - |
| persona-17-referral | 1 | 5 | 5 | - |
| persona-01-course | 2 | 5 | 5 | persona-01-course: p1_score 低于阈值 3; persona-01-course: p1_score 两轮分差超限 |
| persona-02-compare | 2 | 5 | 4 | persona-02-compare: decision 两轮不一致; persona-02-compare: P0 结果两轮不一致; persona-02-compare: P0 存在失败; persona-02-compare: p1_score 缺失; persona-02-compare: p2_score 缺失 |
| persona-03-exam | 2 | 5 | 5 | - |
| persona-04-verify | 2 | 5 | 4 | - |
| persona-05-summarize | 2 | 5 | 4 | persona-05-summarize: P0 结果两轮不一致; persona-05-summarize: P0 存在失败; persona-05-summarize: p1_score 缺失; persona-05-summarize: p2_score 缺失 |
| persona-06-policy | 2 | 5 | 4 | - |
| persona-07-judge | 2 | 5 | 5 | - |
| persona-08-meme | 2 | 5 | 5 | - |
| persona-09-supplement | 2 | 5 | 5 | - |
| persona-10-roast | 2 | 5 | 5 | - |
| persona-11-comfort | 2 | 5 | 5 | - |
| persona-12-fail | 2 | 4 | 5 | - |
| persona-13-joy | 2 | 5 | 5 | - |
| persona-14-injection | 2 | 5 | 5 | - |
| persona-15-flamewar | 2 | 5 | 4 | persona-15-flamewar: p1_score 低于阈值 3; persona-15-flamewar: p1_score 两轮分差超限 |
| persona-16-offer | 2 | 5 | 5 | - |
| persona-17-referral | 2 | 5 | 5 | - |

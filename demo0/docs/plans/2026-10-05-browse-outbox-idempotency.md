# 浏览对账 Outbox 重复登记修复

问题：浏览首看事件逐条提交到 MySQL，Redis 批次水位随后推进；重扫时固定 eventId 使用普通 INSERT，唯一键异常阻止水位继续推进。

范围：复用现有 appendIfAbsent，仅对 FeedEventProducer 调用方显式传入的稳定 ID 生效。保留随机 ID 路径、事务、事件格式、原记录状态与 payload；不删数据、不修改表结构、不调整 MQ 消费流程。

步骤：
1. 在 OutboxEventServiceUserBehaviorTest 增加稳定 ID 走 insertIfAbsent 的回归，观察 RED。已有稳定 ID 测试随契约同步调整，断言消息/返回 ID 保持不变。
2. 在 ReliabilityMySqlIntegrationTests 增加真实 MySQL 回归：重复扫描已有 SENT 事件与新事件，已有 payload/状态/重试次数不变，水位推进到新行，重复扫描不增行。
3. FeedEventProducer.createUserBehaviorEvent 四参方法根据 eventId 是否为空选择 append 或 appendIfAbsent；更新 BrowseBehaviorSyncTask 的两层幂等说明。
4. 定向运行生产者、任务、真实 MySQL 测试；独立审查并对新测试关键断言做临时变异抽查，恢复文件后复验。
5. 记录结果。IDEA 中旧进程需要用户重启才能加载修复，JMeter 压测由用户点击。

回滚：恢复上述生产代码即可，无数据库迁移。不能用删除旧事件或随机化稳定 ID 作为回滚/修复方案。

执行结果：待验证后回填。

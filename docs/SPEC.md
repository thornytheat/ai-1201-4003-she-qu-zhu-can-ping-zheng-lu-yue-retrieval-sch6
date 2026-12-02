# 业务接口与发布契约

`POST /lunch` 接收对象。`text` 为查询内容，`context` 包含业务参数，`limit` 限制返回条数。
`session` 与正整数 `turn` 必须一起出现。只有运营角色可以显式回放 `at`。时间为 UTC Unix 秒，区间左闭右开。
请求中的角色字段不参与授权。HTTP 角色由凭证分配，CLI 的 `--role` 由已获本地数据库访问权限的操作员传入。

`GET /healthz` 返回健康状态和当前发布游标。`GET /routes` 列出所有路由。
`POST /lunch/batch` 接收最多 30 个无会话请求，返回逐条结果与汇总。
`POST /lunch/inspect` 返回查询归一、来源、许可过滤、召回和排序的统计，需要运营角色。

## 发布与回滚

`POST /publications` 需要 `expected_cursor`、`effective` 和 `patch`。
`records` 用于全量档案，`changes` 接收包含 `action`、`id`、`at` 的记录级事件。`upsert` 另带 `record`。
档案记录需要 `id`、`label`，可带 `begin`、`until`、`updated`、`text`、`tags`、`roles` 与 `meta`。
发布游标单调递增。SQLite 事务并发比较当前游标。冲突返回 409，运营员可查看 `GET /versions` 后重提。
回滚请求提供 `expected_cursor`、`generation`、`effective`。回滚产生新游标，保留中间发布历史。
回执包含游标、来源摘要、原因码、匹配证据和实际业务行动。需要转人工时 `status` 为 `manual-review`。

## 午市派餐分配

`context.requested` 是一批要派的券数。回执的 `vouchers` 逐券列出券号、去哪个档口（`counter`）领、对应哪道菜（`id`）以及取餐时限 `collect_before`。
`items` 按菜品汇总同档口的券。券号按档口连续编号，同一档口拿到一段完整券号。

派单按菜品余量从多到少排序候选，把券分给"临期折损"和"档口排队负载"综合最优的档口：临期餐优先派出去少扔盒饭，档口负载升高后把券转到别的档口，避免单子集中排队。
档口 `ready_at` 与 `collect_before` 的差值小于 `config.ranking.slack_safety_seconds`（默认 600 秒）时，该档口被视为备餐余量低于安全线：仍可因相关度被选中，但它的临期加分不再生效，不能靠临期加分挤掉时间宽裕的档口。
`ready_at >= collect_before` 的档口即便临期也不派：预计到截单也备不好。

`reconciliation` 逐档口对账：`promised_portions` 是该档口所有券承诺的总份数，`available_portions` 是该档口可见菜品的实际余量（同档口多道菜取最小值，因为它们共用一份备餐存量），`within_stock` 表示承诺未超出实余。任一道菜也不得承诺超过自身 `portions_available`。
`audit` 会拒绝承诺超出实余或券号未覆盖全部需求的回执。
预算 `budget_cents` 按整批的自付合计卡控，超出预算的券同样转入人工处理。

## 身份与部署

`OPERATOR_KEY` 提供运营密钥。`READER_KEYS` 为 JSON 对象，键是读取密钥，值形如 `{"id":"reader-01","roles":["membership"]}`。
`--sample` 会加载演示角色和固定时钟，供本机操作。服务接收最大 512 KB 的请求体。持久化文件启用 SQLite WAL。
具体的档案字段、查询、变更与业务状态可以查看本工程自带的数据文件。

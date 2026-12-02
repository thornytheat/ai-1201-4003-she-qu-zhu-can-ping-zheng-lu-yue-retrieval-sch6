# 业务模块与运行边界

## 功能模块

| 模块 | 业务模块 | 功能 | 核心代码 | 单元测试 |
|---|---|---|---|---|
| M1 | voucher_intake | 解析请求、约束与可检索词 | `src/mealrelay/voucher_intake/interpretation.py` | `tests/test_voucher_intake.py` |
| M2 | counter_feed | 按发布时钟选择当前版本 | `src/mealrelay/counter_feed/selection.py` | `tests/test_counter_feed.py` |
| M3 | meal_channels | 编制候选与来源证据 | `src/mealrelay/meal_channels/ranking_signals.py` | `tests/test_meal_channels.py` |
| M4 | stock_withdrawals | 过滤不符合执行约束的记录 | `src/mealrelay/stock_withdrawals/restrictions.py` | `tests/test_stock_withdrawals.py` |
| M5 | lunch_mix | 择优与明确降级 | `src/mealrelay/lunch_mix/ordering.py` | `tests/test_lunch_mix.py` |
| M6 | handoff_board | 产出操作回执并汇总 | `src/mealrelay/handoff_board/outcome.py` | `tests/test_handoff_board.py` |

## 退化边界

| 边界 | 输入 | 风险 | 处理 | 代码位置 | 测试 |
|---|---|---|---|---|---|
| TRAP-45 | 组合字符、全角符号与 Emoji 混排 | 重写前后无法定位原文 | 保留原文 Unicode 区间 | `src/mealrelay/voucher_intake/service.py` | `tests/test_voucher_intake.py::TestRequest::test_unicode_offsets` |
| TRAP-42 | 未来记录已到达但还未生效 | 提前参与结果 | 在读视图和候选来源按事件时间裁剪 | `src/mealrelay/counter_feed/selection.py` | `tests/test_counter_feed.py::TestEdition::test_future_record_is_absent_at_query_time` |
| TRAP-26 | 旧游标与新游标竞争发布 | 覆盖当班变更 | 事务内对比游标并拒绝旧写入 | `src/mealrelay/counter_feed/service.py` | `tests/test_counter_feed.py::TestEdition::test_stale_publication_is_rejected` |
| TRAP-54 | 规则或档案切换后复用旧检索结果 | 用旧来源生成新回执 | 当前来源摘要与可见列表共同标识，发布和回滚重算 | `src/mealrelay/counter_feed/selection.py` | `tests/test_counter_feed.py::TestEdition::test_version_replay_restores_old_index` |
| TRAP-43 | 召回源空集 | 除零或误发一个兜底条目 | 明确零覆盖与空召回 | `src/mealrelay/meal_channels/service.py` | `tests/test_meal_channels.py::TestCandidate::test_empty_corpus_remains_defined` |
| TRAP-23 | 临时限制结束时刻 | 相邻窗口被重复禁用 | 使用半开窗口 | `src/mealrelay/stock_withdrawals/contracts.py` | `tests/test_stock_withdrawals.py::TestGate::test_half_open_control_window` |
| TRAP-19 | 全局和单记录限制同时命中 | 规则顺序改变处理结果 | 统一按阶段过滤并对结果归因 | `src/mealrelay/stock_withdrawals/service.py` | `tests/test_stock_withdrawals.py::TestGate::test_overlapping_rules_are_order_independent` |
| TRAP-53 | 长短和空查询混合批请求 | 候选统计相互影响 | 独立计算候选和排序证据 | `src/mealrelay/handoff_board/service.py` | `tests/test_handoff_board.py::TestWorkflow::test_online_and_separate_batch_agree` |
| TRAP-61 | 备餐余量低于安全线的档口靠临期加分胜出 | 集中出单后排队，时间宽裕的档口被挤掉 | 按档口读取 `ready_at` 与截单差值，低余量档口不加临期分 | `src/mealrelay/lunch_mix/ordering.py` | `tests/test_allocation.py::TestSafetyLine::test_tight_prep_margin_cannot_borrow_the_expiry_bonus` |
| TRAP-62 | 同档口多道菜共用一份备餐存量 | 承诺总份数超出实余 | 按档口取最小余量对账，并逐菜限制自身余量 | `src/mealrelay/handoff_board/outcome.py` | `tests/test_allocation.py::TestReconciliation::test_shared_stall_serves_up_to_its_remainder` |
| TRAP-63 | 临期餐到截单也备不好 | 把注定过期的餐派出去 | `ready_at >= collect_before` 一律拒派并计入 `rejected` | `src/mealrelay/handoff_board/outcome.py` | `tests/test_allocation.py::TestCutoff::test_near_expiry_that_cannot_prep_in_time_is_refused` |
| TRAP-64 | 多券派单券号与档口错配 | 领餐人拿着券号找不到档口 | 逐券生成 `vouchers`，券号按档口连续 | `src/mealrelay/handoff_board/outcome.py` | `tests/test_allocation.py::TestSplit::test_voucher_numbers_are_contiguous_per_stall` |

运营员可使用 inspect 查看切换前后的诊断。人工处理、禁售和权限缺失由服务使用同一套查询链路产生。

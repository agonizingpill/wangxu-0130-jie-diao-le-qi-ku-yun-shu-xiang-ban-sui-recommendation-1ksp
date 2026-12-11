# 过夜寄存交接

同趟登记却没装上车的乐器（含运输事故后被装箱计划剔除、仍在库中的乐器）在发车时统一签给**一家**保管方过夜。一份交接单逐件点清，当晚只产生一处寄存费。

## 保管方

| key | 名称 | 恒湿 | 夜间值守 | 备注 |
|---|---|---|---|---|
| `humidity_vault` | 恒湿库 | 是 | 否 | 夜里无人 |
| `repair_room` | 修琴房 | 晴夜是 / 雨夜否 | 是 | 遇雨返潮，雨天丧失恒湿条件 |

存放条件由乐器自身推导，也可用请求字段显式指定：

- 怕受潮（默认 `family = violin`，或出现在 `humidity_instruments` 中）→ 需要恒湿。
- 箱体有未清除的运输事故（如竖琴弦轴/箱扣报损），或出现在 `attended_instruments` 中 → 需要夜间值守。

选择规则：先比较未满足条件数；缺口相同时恒湿缺口优先于值守缺口，再按固定 key 决胜。因此晴夜能值夜且不返潮的修琴房胜出，雨夜改由恒湿库胜出。两家都肯收，系统只签一家。

## 命令

| 命令 | 角色 | 说明 |
|---|---|---|
| `open-custody-handoff` | operator/admin | 按车次清点未装车乐器并开单；同车次重试返回原单，不重复开单 |
| `release-custody-instrument` | operator/admin | 登记晚到接走（如专车），逐件释放 |
| `inspect-custody-handoff` | 全部 | 按车次查交接结果：签给哪家、原始两件、当前仍在照看的乐器 |
| `list-pending-custody` | 全部 | 按车次点清待寄存乐器号，支持 `after`/`limit` 游标分页 |

`open-custody-handoff` 与 `list-pending-custody` 复用装箱计划入参：`tour`、`performer`、`vehicle_limit_kg`，另加 `rain`（布尔）与可选的 `humidity_instruments`、`attended_instruments`。

## 关键语义

- **整趟都装走不开单**：返回 `status = "no_handoff"`、`reason = "all_packed"`，且没有交接单，`inspect-custody-handoff` 对该车次返回 404。
- **同车次不重复开单**：已存在交接单时返回 `status = "already_signed"`、`receipt_reused = true`，原单的保管方与逐件清单不变。配合 HTTP `Idempotency-Key` 可在网络重试时安全重放。
- **晚到接走**：`release-custody-instrument` 把单件标记为已接走；`inspect` 的 `instruments` 始终保留当时交接的完整清单，`in_custody` 只列当前仍由该保管方照看的乐器，`released` 列已接走的。同一接走凭证重试返回 `already_released`，不重复记录。
- **点件性能**：`custody_items` 与 `custody_handoffs` 上建有索引，待寄存点件查询走索引，30 次连续查询至少 29 次在 8 毫秒内返回（见 `tests/test_custody.py`）。每件乐器可挂多张核准荐单（场景测试为每件 32 张），不影响点件路径。

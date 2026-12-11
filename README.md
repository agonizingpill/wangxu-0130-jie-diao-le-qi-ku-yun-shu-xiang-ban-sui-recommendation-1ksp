# 借调 · 乐器库运输箱伴随推荐

巡演乐器防震运输箱组合 → 满足乐手装卸偏好与车辆载重的装箱建议

## 工作台命令

| 操作 | HTTP / CLI 命令 | 主输入 | 结果字段 |
|---|---|---|---|
| 巡演行程 | `tour` | city, days | rank, score |
| 乐器箱设备 | `instrument` | tour_key, family, weight | rank, score |
| 运输箱 | `case` | instrument_key, shell, capacity | rank, score |
| 乐手偏好 | `preference` | case_key, performer, ease | rank, score |
| 装箱推荐 | `recommendation` | preference_key, case_key, approved | rank, score |

首次启动需要 Python 3.11.2，无需安装依赖。数据库默认写到 `data/service.sqlite3`。

```sh
python3 -m app seed
python3 -m app demo
python3 -m app commands --role operator
python3 -m app call inspect-recommendation --body '{"ref": "rec-7"}' 
python3 -m unittest
pytest -q
docker compose up -d --build --wait
```

HTTP 的 `POST /session` 接收 `role` 与 `password`，业务指令由 `POST /commands/<命令>` 执行。观测、操作、管理角色的本地开发密码依次为 `viewer-demo`、`operator-demo`、`admin-demo`。

每个业务命令都有 `inspect-`、`history-`、`withdraw-` 和 `list-` 对应入口。首次登记使用 0 版；更新携带 `expected_revision`。查询会逐层核对发布或撤回记录。只有管理角色可撤回记录，历史读取限于操作和管理角色。

运行说明见 [HTTP 命令](docs/http.md)、[持久化](docs/persistence.md)、[业务操作](docs/workflow.md)。采用 MIT 许可证。


## 在线接口

乐团装车库根据乐手装卸偏好、壳体保护和车辆可用载重组合运输箱。多选一背包规划保证一件乐器仅占一个运输箱，偏好随时间衰减。运输事故登记会从后续规划移除对应箱体。

```sh
python3 -m app call plan-tour-cases --body '{"tour": "tour-winter", "performer": "岑号", "vehicle_limit_kg": 40, "days_on_road": 8, "preference_age_days": 30}'
```

确认数据的在线传播时，查询 `inspect-recommendation` 可读取持久化回执。

## 过夜寄存交接

发车时，同趟登记却没装上车的乐器（含运输事故后被装箱计划剔除、仍在库中的乐器）统一签给一家保管方过夜，一份交接单逐件点清，当晚只付一处寄存费。整趟都装走不开单，同车次重试不重复开单；签单后的晚到接走逐件释放，原单始终保留签给哪家、当时交了哪两件。规则与命令见 [过夜寄存交接](docs/custody.md)。

```sh
python3 -m app call open-custody-handoff --role operator --request-key handoff-winter \
  --body '{"tour": "tour-winter", "performer": "岑号", "vehicle_limit_kg": 40, "rain": true}'
python3 -m app call list-pending-custody --body '{"tour": "tour-winter", "performer": "岑号", "vehicle_limit_kg": 40}'
python3 -m app call inspect-custody-handoff --body '{"tour": "tour-winter"}'
```

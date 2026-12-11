# 业务操作路径

巡演乐器防震运输箱组合 → 满足乐手装卸偏好与车辆载重的装箱建议

| 接续来源 | 操作 | 可核验结果 |
|---|---|---|
| 上游登记 | `tour` | `{"rank": 1, "score": 83}` |
| tours | `instrument` | `{"rank": 1, "score": 82}` |
| instruments | `case` | `{"rank": 1, "score": 100}` |
| cases | `preference` | `{"rank": 1, "score": 94}` |
| preferences、cases | `recommendation` | `{"rank": 1, "score": 100}` |

先执行 `python3 -m app demo`。示例会在临时数据库内重放当前结果、传入脏输入、撤回源记录、重新读取下游结果。`fixtures/desk.json` 可作为真实输入格式示例。


## 装运事故

`report-case-damage` 接收箱体 `case`、事件凭证 `incident` 和 `reason`。同凭证重试可安全获得原有状态，原因或箱体更改需使用新凭证。

## 过夜寄存交接

发车时同趟登记却没装车的乐器（含事故后被装箱计划剔除、仍在库中的乐器）统一签给一家保管。详见 [过夜寄存交接](custody.md)。

| 接续来源 | 操作 | 可核验结果 |
|---|---|---|
| 装箱计划、事故登记 | `open-custody-handoff` | `{"status": "signed", "custodian": "repair_room", "instruments": [...]}` |
| 交接单 | `release-custody-instrument` | `{"status": "released", "in_custody": [...], "released": [...]}` |
| 交接单 | `inspect-custody-handoff` | 原单 `instruments` 与当前 `in_custody` 分开返回 |

整趟都装走时 `open-custody-handoff` 返回 `{"status": "no_handoff"}` 且不建单；同车次重试返回 `already_signed`，不重复开单收费。

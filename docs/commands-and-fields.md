# 请求字段和参照关系

- `tour` 读取 city, days，关联 无外部记录。示例请求 `{"ref": "tour-winter", "city": "海州", "days": 14}`。
- `instrument` 读取 tour_key, family, weight，关联 tours。示例请求 `{"ref": "horn-7", "tour_key": "tour-winter", "family": "horn", "weight": 18, "tours": "tour-winter"}`。
- `case` 读取 instrument_key, shell, capacity，关联 instruments。示例请求 `{"ref": "case-7", "instrument_key": "horn-7", "shell": "foam", "capacity": 32, "instruments": "horn-7"}`。
- `preference` 读取 case_key, performer, ease，关联 cases。示例请求 `{"ref": "pref-7", "case_key": "case-7", "performer": "岑号", "ease": 8, "cases": "case-7"}`。
- `recommendation` 读取 preference_key, case_key, approved，关联 preferences, cases。示例请求 `{"ref": "rec-7", "preference_key": "pref-7", "case_key": "case-7", "approved": true, "preferences": "pref-7", "cases": "case-7"}`。

## 过夜寄存交接

- `open-custody-handoff` 读取 tour, performer, vehicle_limit_kg, rain（可选 humidity_instruments, attended_instruments），关联 tours 并复用装箱计划。示例请求 `{"tour": "tour-winter", "performer": "岑号", "vehicle_limit_kg": 40, "rain": true}`。
- `list-pending-custody` 读取同装箱计划字段，分页字段 after, limit。返回同趟登记却未装车的乐器号。
- `release-custody-instrument` 读取 tour, instrument, transport，关联 custody_handoffs, custody_items。
- `inspect-custody-handoff` 读取 tour，返回原单保管方、原始交接清单 instruments、当前在照看 in_custody、已接走 released。

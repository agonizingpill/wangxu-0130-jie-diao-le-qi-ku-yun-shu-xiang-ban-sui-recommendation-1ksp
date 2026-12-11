"""过夜寄存交接 · 同趟未装车乐器统一签给一家保管。

规则来自库管的过夜寄存流程：

* 发车时，同趟登记但没有装上车的乐器（含因运输事故被装箱计划剔除、仍在库里的
  乐器）一起交给一家保管方，交接单逐件点清。
* 保管方只有恒湿库与修琴房两家，当晚只付得起一处寄存费，因此一份交接单只签
  给一家；选择由各乐器的存放条件（恒湿、夜间值守）与保管方能力决定。
* 整趟都装走时不开单。
* 同车次重试交接不重复开单，原单始终保留当时签给哪家、交了哪两件。
* 签单后晚到的接走记录逐件释放，查询只返回当前仍由该保管方照看的乐器。
"""
from dataclasses import dataclass

from domain import instruments, tour_freight, tours
from domain.contract import require_int, require_text
from runtime.errors import BusinessError


@dataclass(frozen=True)
class Custodian:
    key: str
    label: str
    stable_humidity: bool
    night_attendant: bool


# 恒湿库：恒湿但夜里没人；修琴房：本身可恒湿且有人值夜，但遇雨返潮（雨天丧失
# 恒湿条件）。
CUSTODIANS = (
    Custodian("humidity_vault", "恒湿库", stable_humidity=True, night_attendant=False),
    Custodian("repair_room", "修琴房", stable_humidity=True, night_attendant=True),
)

# 小提琴（怕受潮）。
DEFAULT_HUMIDITY_FAMILIES = frozenset({"violin"})


def _require_bool(body, name, default=False):
    value = body.get(name, default)
    if type(value) is bool:
        return value
    raise BusinessError(f"{name} expects a boolean", 400, code="invalid_field")


def _require_text_list(body, name, limit=80):
    value = body.get(name, ())
    if isinstance(value, (list, tuple)) and all(
        isinstance(entry, str) and 0 < len(entry.strip()) <= limit for entry in value
    ):
        return tuple(entry.strip() for entry in value)
    raise BusinessError(f"{name} expects a list of text references", 400, code="invalid_field")


def registered_instruments(conn, tour_key):
    """同趟登记且当前仍有效的乐器，按乐器号排序，保证逐件点清顺序确定。"""
    rows = conn.execute(
        "SELECT ref FROM instruments_current WHERE withdrawn=0 AND tours_ref=? ORDER BY ref",
        (tour_key,),
    ).fetchall()
    live = []
    for row in rows:
        item = instruments.read_live(conn, row["ref"])
        if item is not None:
            live.append(item)
    return live


def remaining_instruments(conn, body):
    """同趟登记却没装上车的乐器。

    装箱计划只挑选无运输事故、可发运的箱体；因箱扣报损而被剔除的乐器不会出现在
    装车结果里，但乐器本身仍在库中，因此属于过夜寄存的清点对象。
    """
    plan = tour_freight.packing_plan(conn, body, "operator")
    packed = {entry["instrument"] for entry in plan["cases"]}
    tour_key = body["tour"]
    remaining = [item for item in registered_instruments(conn, tour_key) if item["ref"] not in packed]
    return plan, remaining


def _instrument_needs(conn, item, body):
    explicit_humidity = _require_text_list(body, "humidity_instruments")
    explicit_attended = _require_text_list(body, "attended_instruments")
    blocked_cases = {
        row["case_ref"] for row in conn.execute("SELECT case_ref FROM transit_incidents WHERE cleared=0")
    }
    needs_humidity = item["ref"] in explicit_humidity or item["family"] in DEFAULT_HUMIDITY_FAMILIES
    needs_attendant = item["ref"] in explicit_attended
    if not needs_attendant:
        cases = conn.execute(
            "SELECT ref FROM cases_current WHERE withdrawn=0 AND instruments_ref=? ORDER BY ref",
            (item["ref"],),
        ).fetchall()
        needs_attendant = any(row["ref"] in blocked_cases for row in cases)
    return needs_humidity, needs_attendant


def choose_custodian(needs, rain):
    """根据各乐器条件与保管方能力选出唯一一家，并给出逐条件判定。"""
    require_humidity = any(humidity for humidity, _attended in needs)
    require_attendant = any(attended for _humidity, attended in needs)
    evidence = []
    scored = []
    for custodian in CUSTODIANS:
        humidity_capable = custodian.stable_humidity
        attendant_capable = custodian.night_attendant
        # 修琴房遇雨返潮，雨天无法满足恒湿要求。
        if rain and custodian.key == "repair_room":
            humidity_capable = False
        humidity_gap = int(require_humidity and not humidity_capable)
        attendant_gap = int(require_attendant and not attendant_capable)
        gaps = humidity_gap + attendant_gap
        scored.append((gaps, humidity_gap, attendant_gap, custodian.key, custodian,
                       humidity_capable, attendant_capable))
        evidence.append({
            "custodian": custodian.key,
            "label": custodian.label,
            "stable_humidity": humidity_capable,
            "night_attendant": attendant_capable,
            "gaps": gaps,
        })
    # 先满足全部条件；无法两全时让未满足条件最少的一家接收。缺口数相同时，恒湿
    # 缺口比值守缺口更重（受潮损伤不可逆，且修琴房遇雨必然返潮），再比值守缺口
    # 与固定次序。晴夜修琴房不返潮且能值夜因而胜出；雨夜恒湿库胜出。
    _gaps, _h_gap, _a_gap, _key, chosen, _h, _a = min(
        scored, key=lambda entry: (entry[0], entry[1], entry[2], entry[3])
    )
    return chosen, evidence, require_humidity, require_attendant


def _receipt_for(tour_key):
    return f"custody-{tour_key}"


def _handoff_row(conn, receipt):
    return conn.execute("SELECT * FROM custody_handoffs WHERE receipt=?", (receipt,)).fetchone()


def _item_rows(conn, receipt):
    return conn.execute(
        "SELECT * FROM custody_items WHERE receipt=? ORDER BY position",
        (receipt,),
    ).fetchall()


def _serialize_handoff(conn, row):
    items = _item_rows(conn, row["receipt"])
    return {
        "receipt": row["receipt"],
        "tour": row["tour_key"],
        "tour_revision": row["tour_revision"],
        "custodian": row["custodian"],
        "custodian_label": row["custodian_label"],
        "rain": bool(row["rain"]),
        "instruments": [item["instrument_ref"] for item in items],
        "in_custody": [item["instrument_ref"] for item in items if not item["released"]],
        "released": [item["instrument_ref"] for item in items if item["released"]],
    }


def handoff(conn, body, role):
    tour_key = require_text(body, "tour", limit=80)
    rain = _require_bool(body, "rain")
    tour = tours.read_live(conn, tour_key)
    if tour is None:
        raise BusinessError("Tour is not currently active", code="stale_reference")

    receipt = _receipt_for(tour_key)
    existing = _handoff_row(conn, receipt)
    if existing is not None:
        # 同车次重试交接：不重复开单、不重复收费，返回原单。
        return {**_serialize_handoff(conn, existing), "status": "already_signed", "receipt_reused": True}

    plan, remaining = remaining_instruments(conn, body)
    if not remaining:
        # 整趟都已装走，不开单。
        return {"status": "no_handoff", "reason": "all_packed", "tour": tour_key,
                "custodian": None, "instruments": []}

    needs = [_instrument_needs(conn, item, body) for item in remaining]
    chosen, evidence, require_humidity, require_attendant = choose_custodian(needs, rain)

    conn.execute(
        "INSERT INTO custody_handoffs (receipt, tour_key, tour_revision, custodian, custodian_label, rain) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (receipt, tour_key, tour["revision"], chosen.key, chosen.label, int(rain)),
    )
    for position, (item, (needs_humidity, needs_attendant)) in enumerate(zip(remaining, needs)):
        conn.execute(
            "INSERT INTO custody_items (receipt, instrument_ref, position, needs_stable_humidity, needs_night_attendant) "
            "VALUES (?, ?, ?, ?, ?)",
            (receipt, item["ref"], position, int(needs_humidity), int(needs_attendant)),
        )
    result = _serialize_handoff(conn, _handoff_row(conn, receipt))
    return {
        **result,
        "status": "signed",
        "receipt_reused": False,
        "requires_stable_humidity": require_humidity,
        "requires_night_attendant": require_attendant,
        "packed": [entry["instrument"] for entry in plan["cases"]],
        "custodian_options": evidence,
    }


def release_instrument(conn, body, role):
    tour_key = require_text(body, "tour", limit=80)
    instrument_ref = require_text(body, "instrument", limit=80)
    transport = require_text(body, "transport", limit=80)
    receipt = _receipt_for(tour_key)
    handoff_row = _handoff_row(conn, receipt)
    if handoff_row is None:
        raise BusinessError("No custody handoff for this tour", 404, code="not_found")
    item = conn.execute(
        "SELECT * FROM custody_items WHERE receipt=? AND instrument_ref=?",
        (receipt, instrument_ref),
    ).fetchone()
    if item is None:
        raise BusinessError("Instrument is not listed on this handoff", code="stale_reference")
    prior = conn.execute(
        "SELECT transport FROM custody_pickups WHERE receipt=? AND instrument_ref=?",
        (receipt, instrument_ref),
    ).fetchone()
    if prior is not None:
        # 同一接走凭证重试安全，不重复记录。
        return {"receipt": receipt, "instrument": instrument_ref, "transport": prior["transport"],
                "status": "already_released"}
    conn.execute(
        "INSERT INTO custody_pickups (receipt, instrument_ref, transport) VALUES (?, ?, ?)",
        (receipt, instrument_ref, transport),
    )
    conn.execute(
        "UPDATE custody_items SET released=1 WHERE receipt=? AND instrument_ref=?",
        (receipt, instrument_ref),
    )
    return _serialize_handoff(conn, handoff_row) | {"status": "released", "transport": transport}


def inspect_handoff(conn, body, role):
    tour_key = require_text(body, "tour", limit=80)
    receipt = _receipt_for(tour_key)
    row = _handoff_row(conn, receipt)
    if row is None:
        raise BusinessError("No custody handoff for this tour", 404, code="not_found")
    return _serialize_handoff(conn, row)


def list_pending(conn, body, role):
    """按车次点清待寄存乐器号（同趟登记却还没装走的乐器）。"""
    tour_key = require_text(body, "tour", limit=80)
    require_text(body, "performer", limit=80)
    require_int(body, "vehicle_limit_kg", 1, 2000)
    cursor = require_text(body, "after", limit=80, default="", allow_empty=True)
    maximum = require_int(body, "limit", 1, 100, default=25)
    if tours.read_live(conn, tour_key) is None:
        raise BusinessError("Tour is not currently active", code="stale_reference")
    _plan, remaining = remaining_instruments(conn, body)
    refs = [item["ref"] for item in remaining if item["ref"] > cursor]
    entries = refs[:maximum]
    return {"tour": tour_key, "entries": entries,
            "after": entries[-1] if len(entries) == maximum else None}

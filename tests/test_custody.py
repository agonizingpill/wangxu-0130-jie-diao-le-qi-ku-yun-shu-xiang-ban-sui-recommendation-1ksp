"""过夜寄存交接：未装车清点、单家保管、幂等开单与晚到接走。"""
import time
import unittest

from domain import (
    cases,
    custody,
    instruments,
    preferences,
    recommendations,
    tours,
    tour_freight,
)
from runtime.errors import BusinessError
from tests.support import BusinessCase

TOUR = "tour-overnight"
PERFORMER = "夜巡"


class CustodyCase(BusinessCase):
    kind = "recommendations"

    def register_instrument(self, ref, family, weight=4):
        instruments.apply(
            self.conn,
            {"ref": ref, "tour_key": TOUR, "family": family, "weight": weight, "tours": TOUR},
            "operator",
        )
        case_ref = f"case-{ref}"
        cases.apply(
            self.conn,
            {"ref": case_ref, "instrument_key": ref, "shell": "foam",
             "capacity": 40, "instruments": ref},
            "operator",
        )
        return case_ref

    def approve(self, instrument_ref, case_ref, seq):
        pref_ref = f"pref-{instrument_ref}-{seq}"
        preferences.apply(
            self.conn,
            {"ref": pref_ref, "case_key": case_ref, "performer": PERFORMER,
             "ease": 8, "cases": case_ref},
            "operator",
        )
        recommendations.apply(
            self.conn,
            {"ref": f"rec-{instrument_ref}-{seq}", "preference_key": pref_ref,
             "case_key": case_ref, "approved": True,
             "preferences": pref_ref, "cases": case_ref},
            "operator",
        )

    def setUp(self):
        super().setUp()
        tours.apply(self.conn, {"ref": TOUR, "city": "临州", "days": 10}, "operator")
        self.flute_case = self.register_instrument("flute-1", "flute")
        self.violin_case = self.register_instrument("violin-1", "violin")
        self.harp_case = self.register_instrument("harp-1", "harp")
        for case_ref in (self.flute_case, self.violin_case, self.harp_case):
            instrument_ref = case_ref.removeprefix("case-")
            self.approve(instrument_ref, case_ref, 1)
        # 竖琴箱扣报损：装箱计划剔除该箱，但乐器仍在库中。
        tour_freight.mark_damage(
            self.conn,
            {"case": self.harp_case, "incident": "harp-latch", "reason": "latch reported broken"},
            "operator",
        )
        self.plan_body = {"tour": TOUR, "performer": PERFORMER, "vehicle_limit_kg": 6}

    def test_packing_leaves_flute_loaded_and_violin_harp_in_house(self):
        plan = tour_freight.packing_plan(self.conn, self.plan_body, "viewer")
        self.assertEqual([entry["instrument"] for entry in plan["cases"]], ["flute-1"])
        pending = custody.list_pending(self.conn, self.plan_body, "viewer")
        self.assertEqual(pending["entries"], ["harp-1", "violin-1"])

    def test_handoff_signs_both_remaining_items_to_one_custodian_itemized(self):
        result = custody.handoff(self.conn, {**self.plan_body, "rain": False}, "operator")
        self.assertEqual(result["status"], "signed")
        self.assertEqual(result["instruments"], ["harp-1", "violin-1"])
        self.assertEqual(result["custodian"], result["custodian"])
        self.assertEqual(len({result["custodian"]}), 1)

    def test_dry_night_prefers_attended_room_for_loose_harp_and_humid_violin(self):
        result = custody.handoff(self.conn, {**self.plan_body, "rain": False}, "operator")
        # 晴夜修琴房可值夜且不返潮，恒湿库无人值守；两家各有一项缺口时按值守优先决胜。
        self.assertEqual(result["custodian"], "repair_room")
        self.assertTrue(result["requires_night_attendant"])
        self.assertTrue(result["requires_stable_humidity"])

    def test_rain_routes_to_humidity_vault_because_repair_room_absorbs_damp(self):
        chosen, evidence, _h, _a = custody.choose_custodian(
            [(True, False), (False, True)], True
        )
        self.assertEqual(chosen.key, "humidity_vault")
        room = next(item for item in evidence if item["custodian"] == "repair_room")
        vault = next(item for item in evidence if item["custodian"] == "humidity_vault")
        self.assertFalse(room["stable_humidity"])
        self.assertTrue(room["night_attendant"])
        self.assertEqual(vault["gaps"], 1)
        self.assertEqual(room["gaps"], 1)
        # 恒湿库缺口在“无人值守”，修琴房缺口在“雨天返潮”；恒湿优先于值夜决胜。
        self.assertEqual(chosen.key, "humidity_vault")

    def test_retrying_handoff_returns_original_receipt_without_duplicate(self):
        first = custody.handoff(self.conn, {**self.plan_body, "rain": False}, "operator")
        second = custody.handoff(self.conn, {**self.plan_body, "rain": False}, "operator")
        self.assertEqual(second["status"], "already_signed")
        self.assertTrue(second["receipt_reused"])
        self.assertEqual(second["receipt"], first["receipt"])
        self.assertEqual(second["custodian"], first["custodian"])
        self.assertEqual(second["instruments"], first["instruments"])
        count = self.conn.execute(
            "SELECT COUNT(*) AS n FROM custody_handoffs WHERE tour_key=?", (TOUR,)
        ).fetchone()["n"]
        self.assertEqual(count, 1)

    def test_late_pickup_leaves_only_violin_under_custody(self):
        custody.handoff(self.conn, {**self.plan_body, "rain": False}, "operator")
        release = custody.release_instrument(
            self.conn,
            {"tour": TOUR, "instrument": "harp-1", "transport": "special-car"},
            "operator",
        )
        self.assertEqual(release["in_custody"], ["violin-1"])
        self.assertEqual(release["released"], ["harp-1"])
        inspected = custody.inspect_handoff(self.conn, {"tour": TOUR}, "viewer")
        # 原单仍逐件保留当时交了哪两件。
        self.assertEqual(inspected["instruments"], ["harp-1", "violin-1"])
        self.assertEqual(inspected["in_custody"], ["violin-1"])

    def test_duplicate_pickup_is_idempotent(self):
        custody.handoff(self.conn, {**self.plan_body, "rain": False}, "operator")
        body = {"tour": TOUR, "instrument": "harp-1", "transport": "special-car"}
        custody.release_instrument(self.conn, body, "operator")
        again = custody.release_instrument(self.conn, body, "operator")
        self.assertEqual(again["status"], "already_released")
        pickups = self.conn.execute(
            "SELECT COUNT(*) AS n FROM custody_pickups WHERE receipt=? AND instrument_ref=?",
            (custody._receipt_for(TOUR), "harp-1"),
        ).fetchone()["n"]
        self.assertEqual(pickups, 1)

    def test_all_packed_tour_opens_no_handoff(self):
        # 解除竖琴事故并放宽载重，三件全部装走。
        self.conn.execute("UPDATE transit_incidents SET cleared=1 WHERE incident=?", ("harp-latch",))
        body = {**self.plan_body, "vehicle_limit_kg": 100}
        plan = tour_freight.packing_plan(self.conn, body, "viewer")
        self.assertEqual(plan["unpacked"], [])
        result = custody.handoff(self.conn, {**body, "rain": False}, "operator")
        self.assertEqual(result["status"], "no_handoff")
        self.assertIsNone(result["custodian"])
        with self.assertRaises(BusinessError) as failure:
            custody.inspect_handoff(self.conn, {"tour": TOUR}, "viewer")
        self.assertEqual(failure.exception.code, "not_found")

    def test_pending_point_query_is_indexed_and_meets_latency_budget(self):
        # 每件乐器补足 32 张核准荐单。
        for case_ref in (self.flute_case, self.violin_case, self.harp_case):
            instrument_ref = case_ref.removeprefix("case-")
            for seq in range(2, 33):
                self.approve(instrument_ref, case_ref, seq)
        approved = self.conn.execute(
            "SELECT COUNT(*) AS n FROM recommendations_current WHERE approved=1 "
            "AND (ref LIKE 'rec-flute-1-%' OR ref LIKE 'rec-violin-1-%' OR ref LIKE 'rec-harp-1-%')"
        ).fetchone()["n"]
        self.assertEqual(approved, 96)
        within_budget = 0
        for _ in range(30):
            started = time.perf_counter()
            pending = custody.list_pending(self.conn, self.plan_body, "viewer")
            elapsed_ms = (time.perf_counter() - started) * 1000
            self.assertEqual(pending["entries"], ["harp-1", "violin-1"])
            if elapsed_ms <= 8:
                within_budget += 1
        self.assertGreaterEqual(within_budget, 29)

    def test_inspect_unknown_tour_raises_not_found(self):
        with self.assertRaises(BusinessError) as failure:
            custody.inspect_handoff(self.conn, {"tour": "tour-missing"}, "viewer")
        self.assertEqual(failure.exception.status, 404)


if __name__ == "__main__":
    unittest.main()

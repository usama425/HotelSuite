"""Pure-logic tests: no database needed."""

from datetime import date, datetime, time, timedelta

try:
	from frappe.tests import UnitTestCase
except ImportError:  # Frappe 14 and 15
	from frappe.tests.utils import FrappeTestCase as UnitTestCase

from hotel_suite.utils.calculations import (
	HOUSEKEEPING_FLOW,
	RESERVATION_FLOW,
	assign_rooms,
	audit_allowed,
	auto_audit_due,
	block_overlaps,
	can_transition,
	cancellation_fee,
	check_in_datetime,
	check_out_departure,
	city_tax,
	combine_adjustments,
	deposit_terms,
	extra_qty_due,
	folio_totals,
	free_by_night,
	free_cancellation_until,
	inclusion_total,
	is_weekend,
	lead_days,
	money,
	night_price,
	nights_to_post_at_check_out,
	no_show_fee,
	occupancy_stats,
	overlaps,
	pick_rate_row,
	plan_room_task,
	quote_stay,
	room_ready,
	room_status_after,
	route_window,
	rule_amount,
	sellable,
	split_amount,
	split_night,
	split_tax,
	stay_nights,
	tax_summary,
	to_time,
)

MON = date(2026, 11, 9)  # a Monday
ROWS = [
	{"room_type": "Deluxe", "rate": 100, "weekend_rate": 130, "extra_adult": 30},
	{"room_type": "Deluxe", "from_date": date(2026, 12, 1), "to_date": date(2027, 1, 31), "rate": 120},
	{
		"room_type": "Deluxe",
		"from_date": date(2026, 12, 20),
		"to_date": date(2027, 1, 3),
		"rate": 180,
		"min_stay": 3,
	},
	{
		"room_type": "Deluxe",
		"from_date": date(2026, 11, 25),
		"to_date": date(2026, 11, 25),
		"rate": 0,
		"stop_sell": 1,
	},
	{"room_type": "Single", "rate": 70},
]
PRICING = {
	"rows": ROWS,
	"weekend_days": ("Friday", "Saturday"),
	"base_occupancy": 2,
	"rack_rate": 90,
	"extra_adult_rate": 25,
	"extra_child_rate": 15,
}
FLEXIBLE = {
	"free_cancellation_hours": 48,
	"late_cancellation_fee": "First Night",
	"no_show_fee": "Full Stay",
	"deposit_rule": "Percent of Stay",
	"deposit_value": 25,
	"deposit_due_days": 7,
}


class TestDatesAndRates(UnitTestCase):
	def test_money_rounds_half_up(self):
		self.assertEqual(money(2.675), 2.68)
		self.assertEqual(money(-2.675), -2.68)
		self.assertEqual(money(None), 0.0)

	def test_nights_and_overlaps(self):
		self.assertEqual(
			stay_nights(MON, MON + timedelta(days=3)), [MON + timedelta(days=i) for i in range(3)]
		)
		self.assertEqual(stay_nights("2026-11-09", "2026-11-09"), [])
		# a guest leaving on the 12th does not overlap one arriving on the 12th
		self.assertFalse(overlaps("2026-11-09", "2026-11-12", "2026-11-12", "2026-11-14"))
		self.assertTrue(overlaps("2026-11-09", "2026-11-12", "2026-11-11", "2026-11-14"))
		# a block until the 12th (night included) does overlap a stay arriving on the 12th
		self.assertTrue(block_overlaps("2026-11-10", "2026-11-12", "2026-11-12", "2026-11-13"))
		self.assertFalse(block_overlaps("2026-11-10", "2026-11-11", "2026-11-12", "2026-11-13"))

	def test_times_from_the_database(self):
		self.assertEqual(to_time(timedelta(hours=14, minutes=30)), time(14, 30))
		self.assertEqual(to_time("09:05:00.000000"), time(9, 5))
		self.assertEqual(to_time(None), time(0, 0))

	def test_most_specific_rate_row_wins(self):
		self.assertEqual(pick_rate_row(ROWS, "Deluxe", "2026-11-10")["rate"], 100)
		self.assertEqual(pick_rate_row(ROWS, "Deluxe", "2026-12-05")["rate"], 120)
		self.assertEqual(pick_rate_row(ROWS, "Deluxe", "2026-12-24")["rate"], 180)
		self.assertIsNone(pick_rate_row(ROWS, "Suite", "2026-12-24"))

	def test_night_price_weekend_extra_guests_and_fallback(self):
		self.assertEqual(night_price(MON, "Deluxe", 2, **PRICING)["rate"], 100)
		self.assertEqual(night_price(MON + timedelta(days=4), "Deluxe", 2, **PRICING)["rate"], 130)  # Friday
		# third adult pays the row's extra-adult price; the child pays the room type's child price
		self.assertEqual(night_price(MON, "Deluxe", 3, 1, **PRICING)["rate"], 100 + 30 + 15)
		# one adult with one child: the child fills the second place included in the rate
		self.assertEqual(night_price(MON, "Deluxe", 1, 1, **PRICING)["rate"], 100)
		# no row for the room type: rack rate
		self.assertEqual(night_price(MON, "Suite", 2, **PRICING)["rate"], 90)
		self.assertTrue(night_price("2026-11-25", "Deluxe", 2, **PRICING)["closed"])

	def test_derived_plan_adjustment(self):
		self.assertAlmostEqual(combine_adjustments([-10, 20]), 8.0)
		self.assertEqual(night_price(MON, "Deluxe", 2, **{**PRICING, "adjustment": -12})["rate"], 88)

	def test_quote_with_packages_and_closed_nights(self):
		breakfast = [{"charge_code": "BKF", "basis": "Per Adult", "amount": 15, "included_in_rate": 0}]
		quote = quote_stay(MON, MON + timedelta(days=5), "Deluxe", 2, inclusions=breakfast, **PRICING)
		# Mon-Thu at 100 and Friday at 130
		self.assertEqual(quote["room_total"], 530)
		self.assertEqual(quote["package_total"], 5 * 30)
		self.assertEqual(quote["total"], 680)
		self.assertEqual(quote["average"], 106)
		closed = quote_stay("2026-11-24", "2026-11-27", "Deluxe", 2, **PRICING)
		self.assertEqual(closed["closed"], [date(2026, 11, 25)])
		self.assertEqual(quote_stay("2026-12-22", "2026-12-24", "Deluxe", 2, **PRICING)["min_stay"], 3)

	def test_packages_split_out_of_the_room_revenue(self):
		included = [{"charge_code": "BKF", "basis": "Per Person", "amount": 12, "included_in_rate": 1}]
		self.assertEqual(inclusion_total(included[0], 2, 1), 36)
		split = split_night(150, included, 2, 1)
		self.assertEqual((split["room"], split["included"], split["guest_pays"]), (114, 36, 150))
		self.assertFalse(split_night(30, included, 2, 1)["valid"])


class TestTaxesAndFolios(UnitTestCase):
	def test_inclusive_tax_never_loses_a_cent(self):
		result = split_tax(100, [("VAT", 10), ("Levy", 2)], inclusive=True)
		self.assertEqual(result["net"], 89.29)
		self.assertEqual(result["gross"], 100)
		self.assertEqual(round(result["net"] + sum(t["amount"] for t in result["taxes"]), 2), 100)

	def test_exclusive_tax_and_rebates(self):
		result = split_tax(80, [("VAT", 10)], inclusive=False)
		self.assertEqual((result["net"], result["tax"], result["gross"]), (80, 8, 88))
		rebate = split_tax(-55, [("VAT", 10)], inclusive=True)
		self.assertEqual((rebate["net"], rebate["tax"]), (-50, -5))
		self.assertEqual(split_tax(40, [], inclusive=True)["tax"], 0)

	def test_folio_totals_skip_void_lines(self):
		rows = [
			{"entry_type": "Charge", "amount": 110, "tax_amount": 10},
			{"entry_type": "Charge", "amount": 22, "tax_amount": 2, "is_void": 1},
			{"entry_type": "Charge", "amount": -11, "tax_amount": -1},
			{"entry_type": "Payment", "amount": 60},
			{"entry_type": "Payment", "amount": -5},
		]
		self.assertEqual(folio_totals(rows), {"charges": 99, "tax": 9, "payments": 55, "balance": 44})

	def test_tax_summary_by_tax(self):
		rows = [
			{"entry_type": "Charge", "net_amount": 100, "taxes": [{"tax": "VAT", "rate": 10, "amount": 10}]},
			{"entry_type": "Charge", "net_amount": 50, "taxes": [{"tax": "VAT", "rate": 10, "amount": 5}]},
			{"entry_type": "Payment", "net_amount": 165},
		]
		self.assertEqual(
			tax_summary(rows), [{"tax": "VAT", "rate": 10.0, "taxable_amount": 150, "tax_amount": 15}]
		)

	def test_split_a_charge(self):
		self.assertEqual(split_amount(150, "Percent", 50), (75, 75))
		self.assertEqual(split_amount(100, "Amount", 30), (70, 30))
		self.assertEqual(split_amount(-40, "Amount", -10), (-30, -10))
		for mode, value in (("Percent", 100), ("Amount", 100), ("Amount", -5), ("Amount", 0)):
			with self.assertRaises(ValueError):
				split_amount(100, mode, value)

	def test_routing(self):
		routing = [
			{"charge_group": "Room", "folio_window": "2", "bill_to": "Company"},
			{"charge_group": "All Charges", "folio_window": "3", "bill_to": "Guest"},
		]
		self.assertEqual(route_window("Room", routing), {"window": 2, "bill_to": "Company"})
		self.assertEqual(route_window("Minibar", routing), {"window": 3, "bill_to": "Guest"})
		self.assertEqual(route_window("Room", []), {"window": 1, "bill_to": "Guest"})

	def test_city_tax(self):
		self.assertEqual(city_tax(2.5, "Per Person per Night", 2, 1), 7.5)
		self.assertEqual(city_tax(2.5, "Per Adult per Night", 2, 1), 5)
		self.assertEqual(city_tax(4, "Per Room per Night", 3), 4)
		self.assertEqual(city_tax(0, "Per Room per Night", 3), 0)


class TestPolicies(UnitTestCase):
	RATES = (100, 120, 120)

	def test_fee_rules(self):
		self.assertEqual(rule_amount("First Night", 0, self.RATES), 100)
		self.assertEqual(rule_amount("Percent of Stay", 50, self.RATES), 170)
		self.assertEqual(rule_amount("Full Stay", 0, self.RATES), 340)
		self.assertEqual(rule_amount("Fixed Amount", 500, self.RATES), 340)
		self.assertEqual(rule_amount("No Charge", 0, self.RATES), 0)

	def test_free_cancellation_window(self):
		arrival = date(2026, 11, 20)
		deadline = free_cancellation_until(FLEXIBLE, arrival, "14:00:00")
		self.assertEqual(deadline, datetime(2026, 11, 18, 14, 0))
		self.assertEqual(cancellation_fee(FLEXIBLE, arrival, "14:00:00", deadline, self.RATES), 0)
		late = deadline + timedelta(minutes=1)
		self.assertEqual(cancellation_fee(FLEXIBLE, arrival, "14:00:00", late, self.RATES), 100)
		self.assertEqual(no_show_fee(FLEXIBLE, self.RATES), 340)

	def test_non_refundable(self):
		policy = {"non_refundable": 1, "free_cancellation_hours": 999}
		self.assertIsNone(free_cancellation_until(policy, "2026-12-01", "14:00"))
		self.assertEqual(
			cancellation_fee(policy, "2026-12-01", "14:00", datetime(2026, 11, 1), self.RATES), 340
		)
		self.assertEqual(no_show_fee(policy, self.RATES), 340)

	def test_deposit_is_never_due_after_arrival(self):
		terms = deposit_terms(FLEXIBLE, self.RATES, "2026-11-01", "2026-11-20")
		self.assertEqual(terms, {"amount": 85, "due_date": date(2026, 11, 8)})
		self.assertEqual(
			deposit_terms(FLEXIBLE, self.RATES, "2026-11-17", "2026-11-20")["due_date"], date(2026, 11, 20)
		)
		self.assertEqual(deposit_terms({}, self.RATES, "2026-11-01", "2026-11-20")["amount"], 0)


class TestStaysAndAudit(UnitTestCase):
	def test_status_flows(self):
		self.assertTrue(can_transition(RESERVATION_FLOW, "Confirmed", "Checked In"))
		self.assertTrue(can_transition(RESERVATION_FLOW, "Tentative", "Checked In"))
		self.assertFalse(can_transition(RESERVATION_FLOW, "Checked Out", "Checked In"))
		self.assertFalse(can_transition(RESERVATION_FLOW, "Cancelled", "Confirmed"))
		self.assertTrue(can_transition(HOUSEKEEPING_FLOW, "Done", "Pending"))
		self.assertFalse(can_transition(HOUSEKEEPING_FLOW, "Inspected", "Done"))

	def test_check_out_dates(self):
		self.assertEqual(check_out_departure("2026-11-09", "2026-11-14", "2026-11-11"), date(2026, 11, 11))
		# a guest leaving on the day they arrived still stays one night
		self.assertEqual(check_out_departure("2026-11-09", "2026-11-14", "2026-11-09"), date(2026, 11, 10))
		self.assertEqual(check_out_departure("2026-11-09", "2026-11-11", "2026-11-11"), date(2026, 11, 11))

	def test_nights_still_to_charge_at_check_out(self):
		nights = [
			{"stay_date": "2026-11-09", "posted": 1},
			{"stay_date": "2026-11-10", "posted": 0},
			{"stay_date": "2026-11-11", "posted": 0},
		]
		self.assertEqual(
			nights_to_post_at_check_out(nights, "2026-11-09", "2026-11-11"), [date(2026, 11, 10)]
		)
		same_day = [{"stay_date": "2026-11-09", "posted": 0}, {"stay_date": "2026-11-10", "posted": 0}]
		self.assertEqual(
			nights_to_post_at_check_out(same_day, "2026-11-09", "2026-11-09"), [date(2026, 11, 9)]
		)

	def test_extras(self):
		self.assertEqual(extra_qty_due({"frequency": "Every Night", "qty": 2}, "2026-11-10"), 2)
		self.assertEqual(
			extra_qty_due({"frequency": "Every Night", "qty": 2, "posted_until": "2026-11-10"}, "2026-11-10"),
			0,
		)
		self.assertEqual(extra_qty_due({"frequency": "Once", "qty": 1}, "2026-11-10"), 1)
		self.assertEqual(
			extra_qty_due({"frequency": "Once", "qty": 1, "posted_until": "2026-11-09"}, "2026-11-10"), 0
		)

	def test_availability_and_overbooking(self):
		nights = stay_nights(MON, MON + timedelta(days=2))
		free = free_by_night(nights, 5, {nights[0]: 1}, {nights[0]: 4, nights[1]: 2})
		self.assertEqual(free, {nights[0]: 0, nights[1]: 3})
		self.assertFalse(sellable(free))
		self.assertTrue(sellable(free, overbooking=1))

	def test_occupancy_adr_revpar(self):
		stats = occupancy_stats(30, 2, 21, 2400, complimentary=1)
		self.assertEqual(stats, {"available": 28, "occupancy": 75.0, "adr": 120.0, "revpar": 85.71})
		self.assertEqual(occupancy_stats(0, 0, 0, 0)["occupancy"], 0)

	def test_when_the_night_audit_may_run(self):
		day = date(2026, 11, 9)
		self.assertEqual(audit_allowed(day, datetime(2026, 11, 9, 19, 0), "20:00"), (False, "too_early"))
		self.assertEqual(audit_allowed(day, datetime(2026, 11, 9, 23, 0), "20:00"), (True, ""))
		self.assertEqual(audit_allowed(day, datetime(2026, 11, 10, 2, 0), "20:00"), (True, ""))
		self.assertEqual(audit_allowed(day, datetime(2026, 11, 8, 23, 0), "20:00"), (False, "future"))
		self.assertFalse(auto_audit_due(day, datetime(2026, 11, 9, 23, 0), "03:00"))
		self.assertFalse(auto_audit_due(day, datetime(2026, 11, 10, 2, 59), "03:00"))
		self.assertTrue(auto_audit_due(day, datetime(2026, 11, 10, 3, 0), "03:00"))
		self.assertTrue(auto_audit_due(day, datetime(2026, 11, 12, 1, 0), "03:00"))


class TestHousekeeping(UnitTestCase):
	def test_room_readiness_and_status(self):
		self.assertTrue(room_ready("Clean"))
		self.assertFalse(room_ready("Clean", inspection_required=True))
		self.assertTrue(room_ready("Inspected", inspection_required=True))
		self.assertFalse(room_ready("Dirty"))
		self.assertEqual(room_status_after("In Progress"), "Cleaning")
		self.assertEqual(room_status_after("Done"), "Clean")
		self.assertEqual(room_status_after("Pending", "Failed"), "Dirty")

	def test_task_planning(self):
		self.assertEqual(plan_room_task(True, True, 3, "Dirty"), "Departure Clean")
		self.assertEqual(plan_room_task(False, True, 2, "Dirty"), "Stayover Clean")
		self.assertIsNone(plan_room_task(False, True, 3, "Dirty", stayover_every=2))
		self.assertIsNone(plan_room_task(False, True, 2, "Dirty", stayover_every=0))
		self.assertEqual(plan_room_task(False, False, 0, "Dirty"), "Departure Clean")
		self.assertIsNone(plan_room_task(False, False, 0, "Inspected"))

	def test_rooms_shared_between_attendants(self):
		tasks = [
			{"name": f"T{n}", "room": str(n), "floor": n // 100, "credits": 1}
			for n in (101, 102, 103, 201, 202, 203)
		]
		tasks.append({"name": "VIP", "room": "301", "floor": 3, "credits": 1, "priority": "High"})
		attendants = [{"name": "Ana", "max_credits": 4}, {"name": "Ben", "floors": ["2"], "max_credits": 4}]
		result = assign_rooms(tasks, attendants)
		self.assertEqual(len(result), 7)
		# Ben usually works floor 2 and gets all of it; nobody goes over four credits
		self.assertEqual({t for t, who in result.items() if who == "Ben"} >= {"T201", "T202", "T203"}, True)
		loads = {name: sum(1 for who in result.values() if who == name) for name in ("Ana", "Ben")}
		self.assertTrue(all(load <= 4 for load in loads.values()))
		self.assertEqual(assign_rooms(tasks, []), {})

	def test_existing_loads_are_respected(self):
		tasks = [{"name": "T1", "room": "101", "floor": 1, "credits": 1}]
		result = assign_rooms(tasks, [{"name": "Ana"}, {"name": "Ben"}], loads={"Ana": 6})
		self.assertEqual(result, {"T1": "Ben"})


class TestStayDates(UnitTestCase):
	def test_weekend_nights(self):
		self.assertTrue(is_weekend(date(2026, 5, 1), ("Friday", "Saturday")))  # a Friday
		self.assertFalse(is_weekend(date(2026, 5, 3), ("Friday", "Saturday")))
		self.assertFalse(is_weekend(date(2026, 5, 1)))

	def test_check_in_time(self):
		self.assertEqual(check_in_datetime("2026-05-01", "14:00:00"), datetime(2026, 5, 1, 14, 0))
		self.assertEqual(
			check_in_datetime(date(2026, 5, 1), timedelta(hours=15)), datetime(2026, 5, 1, 15, 0)
		)

	def test_lead_days(self):
		self.assertEqual(lead_days(date(2026, 4, 1), date(2026, 5, 1)), 30)
		self.assertEqual(lead_days(date(2026, 5, 2), date(2026, 5, 1)), 0)

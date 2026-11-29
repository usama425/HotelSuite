# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, getdate, nowdate

from hotel_suite.tests.factories import DOUBLE, SUITE, book, folio, room, sample_hotel, settle
from hotel_suite.utils import front_desk


class TestRoomReservation(FrappeTestCase):
	def setUp(self):
		self.property = sample_hotel()
		self.today = getdate(nowdate())

	def tearDown(self):
		frappe.db.rollback()

	def test_nights_are_priced_and_a_folio_is_opened(self):
		stay = book(nights=3, adults=3)
		# no rate rows for the test room type: rack rate 100 plus one extra adult at 20
		self.assertEqual([n.rate for n in stay.stay_nights], [120, 120, 120])
		self.assertEqual((stay.nights, stay.total_room_charges, stay.average_rate), (3, 360, 120))
		self.assertEqual(stay.cancellation_policy, "Flexible (48 Hours)")
		self.assertTrue(frappe.db.exists("Guest Folio", {"reservation": stay.name, "folio_window": 1}))

	def test_a_room_cannot_be_double_booked(self):
		book(number="101", nights=3)
		with self.assertRaises(frappe.ValidationError):
			book(number="101", arrival=add_days(self.today, 2))
		# leaving on the day the next guest arrives is fine
		book(number="101", arrival=add_days(self.today, 3))

	def test_room_type_cannot_be_oversold(self):
		book(SUITE)
		book(SUITE)
		with self.assertRaises(frappe.ValidationError):
			book(SUITE)
		frappe.db.set_value("Room Type", SUITE, "overbooking_limit", 1)
		frappe.clear_document_cache("Room Type", SUITE)
		self.addCleanup(frappe.clear_document_cache, "Room Type", SUITE)
		self.assertEqual(book(SUITE).status, "Confirmed")

	def test_guests_must_fit_the_room(self):
		with self.assertRaises(frappe.ValidationError):
			book(adults=4)

	def test_status_only_changes_through_actions(self):
		stay = book()
		stay.status = "Checked In"
		with self.assertRaises(frappe.ValidationError):
			stay.save()

	def test_check_in_same_day_departure_and_check_out(self):
		stay = book(number="102", nights=2)
		front_desk.check_in(stay.name)
		self.assertEqual(frappe.db.get_value("Guest Room", room("102"), "occupancy_status"), "Occupied")
		# leaving on the day of arrival: the first night is still charged
		front_desk.post_due_charges(stay.name)
		self.assertEqual(folio(stay.name).total_charges, 100)
		settle(stay.name)
		result = front_desk.check_out(stay.name)
		stay.reload()
		self.assertEqual(stay.status, "Checked Out")
		self.assertTrue(result["early"])
		self.assertEqual(getdate(stay.departure_date), add_days(self.today, 1))
		self.assertEqual(len(result["folios"]), 1)
		self.assertTrue(frappe.db.get_value("Guest Folio", result["folios"][0], "invoice_no"))
		self.assertEqual(frappe.db.get_value("Guest Room", room("102"), "housekeeping_status"), "Dirty")
		self.assertTrue(
			frappe.db.exists(
				"Housekeeping Task",
				{"room": room("102"), "task_type": "Departure Clean", "status": "Pending"},
			)
		)

	def test_check_out_needs_a_settled_folio(self):
		stay = book(number="103", nights=1)
		front_desk.check_in(stay.name)
		front_desk.post_due_charges(stay.name)
		with self.assertRaises(frappe.ValidationError):
			front_desk.check_out(stay.name)

	def test_late_cancellation_is_charged_the_first_night(self):
		# arriving tomorrow is inside the 48-hour window of the flexible policy
		stay = book(arrival=add_days(self.today, 1), nights=2)
		result = front_desk.cancel(stay.name, "Plans changed")
		self.assertEqual(result["fee"], 100)
		self.assertEqual(frappe.db.get_value("Room Reservation", stay.name, "status"), "Cancelled")
		self.assertEqual(folio(stay.name).total_charges, 100)

	def test_early_cancellation_is_free(self):
		stay = book(arrival=add_days(self.today, 10))
		self.assertEqual(front_desk.cancel(stay.name, "Plans changed")["fee"], 0)

# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, flt, getdate, nowdate

from hotel_suite.tests.factories import PROPERTY, book, folio, sample_hotel, set_business_date
from hotel_suite.utils import front_desk
from hotel_suite.utils.settings import business_date


class TestNightAudit(FrappeTestCase):
	def setUp(self):
		self.yesterday = add_days(getdate(nowdate()), -1)
		sample_hotel(business_day=self.yesterday)

	def tearDown(self):
		frappe.db.rollback()
		frappe.clear_document_cache("HotelSuite Settings", "HotelSuite Settings")

	def close_day(self):
		audit = frappe.new_doc("Night Audit")
		audit.property = PROPERTY
		audit.insert()
		audit.submit()
		return audit

	def test_audit_posts_the_night_and_opens_the_next_day(self):
		stay = book(arrival=self.yesterday, nights=3, number="101")
		front_desk.check_in(stay.name)
		audit = self.close_day()
		self.assertEqual(business_date(PROPERTY), getdate(nowdate()))
		self.assertEqual(audit.rooms_sold, 1)
		self.assertEqual(audit.room_revenue, flt(sum(t.net_amount for t in folio(stay.name).transactions), 2))
		self.assertEqual(audit.room_nights_posted, 1)
		self.assertTrue(
			frappe.db.get_value(
				"Reservation Night", {"parent": stay.name, "stay_date": self.yesterday}, "posted"
			)
		)
		self.assertEqual(frappe.db.get_value("Guest Room", "THH-101", "housekeeping_status"), "Dirty")

	def test_arrivals_that_did_not_come_become_no_shows(self):
		stay = book(arrival=self.yesterday, nights=2)
		audit = self.close_day()
		self.assertEqual(frappe.db.get_value("Room Reservation", stay.name, "status"), "No Show")
		self.assertEqual(audit.no_shows, 1)
		# the flexible policy charges the first night
		self.assertEqual(folio(stay.name).total_charges, 100)

	def test_guests_due_out_stop_the_audit(self):
		# a one-night stay that arrived the day before: it is due out on the business date being closed
		set_business_date(add_days(self.yesterday, -1))
		stay = book(arrival=add_days(self.yesterday, -1), nights=1, number="102")
		front_desk.check_in(stay.name)
		front_desk.post_due_charges(stay.name)
		set_business_date(self.yesterday)
		with self.assertRaises(frappe.ValidationError):
			self.close_day()

	def test_a_day_can_only_be_closed_once(self):
		first, second = frappe.new_doc("Night Audit"), frappe.new_doc("Night Audit")
		for audit in (first, second):
			audit.property = PROPERTY
			audit.insert()
		first.submit()
		with self.assertRaises(frappe.ValidationError):
			second.submit()

# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe.tests.utils import FrappeTestCase

from hotel_suite.tests.factories import book, folio, sample_hotel
from hotel_suite.utils import folios, front_desk
from hotel_suite.utils.night_audit import post_stay_night


class TestGuestFolio(FrappeTestCase):
	def setUp(self):
		sample_hotel()
		if not frappe.db.exists("Hotel Company", "Test Company Ltd"):
			frappe.get_doc(
				{"doctype": "Hotel Company", "company_name": "Test Company Ltd", "allow_direct_billing": 1}
			).insert(ignore_permissions=True)

	def tearDown(self):
		frappe.db.rollback()

	def test_posted_lines_cannot_be_edited(self):
		doc = folio(book())
		folios.post_charge(doc, "FNB", 40)
		doc.reload()
		doc.transactions[0].amount = 1
		with self.assertRaises(frappe.ValidationError):
			doc.save()

	def test_routing_sends_the_room_to_the_company(self):
		stay = book(
			number="101",
			company="Test Company Ltd",
			routing=[{"charge_group": "Room", "folio_window": "2", "bill_to": "Company"}],
		)
		front_desk.check_in(stay.name)
		stay.reload()
		post_stay_night(stay, stay.arrival_date)
		company_folio = folio(stay.name, 2)
		self.assertEqual(company_folio.bill_to_name, "Test Company Ltd")
		self.assertEqual(company_folio.total_charges, 100)
		self.assertEqual(folio(stay.name, 1).total_charges, 0)
		self.assertEqual(
			frappe.db.get_value("Reservation Night", stay.stay_nights[0].name, "folio"), company_folio.name
		)
		# the company folio can be settled on account
		folios.post_payment(company_folio, "Direct Bill", company_folio.balance)
		self.assertEqual(company_folio.balance, 0)

	def test_transfer_split_and_void(self):
		stay = book()
		guest_folio = folio(stay)
		folios.post_charge(guest_folio, "FNB", 60)
		folios.post_charge(guest_folio, "BAR", 20)
		second = folios.create_folio(stay)
		folios.split_transaction(guest_folio, guest_folio.transactions[0].name, "Percent", 50, second)
		self.assertEqual((guest_folio.total_charges, second.total_charges), (50, 30))
		folios.transfer_transactions(guest_folio, [guest_folio.transactions[1].name], second)
		self.assertEqual((guest_folio.total_charges, second.total_charges), (30, 50))
		folios.void_transaction(second, second.transactions[0].name, "Wrong guest")
		self.assertEqual(second.total_charges, 20)

	def test_a_folio_closes_only_when_settled(self):
		doc = folio(book())
		folios.post_charge(doc, "SPA", 80)
		with self.assertRaises(frappe.ValidationError):
			folios.close_folio(doc)
		folios.post_payment(doc, "Cash", 80)
		folios.close_folio(doc)
		self.assertEqual(doc.status, "Closed")
		self.assertTrue(doc.invoice_no)

	def test_direct_bill_needs_a_company_folio(self):
		doc = folio(book())
		folios.post_charge(doc, "FNB", 10)
		with self.assertRaises(frappe.ValidationError):
			folios.post_payment(doc, "Direct Bill", 10)

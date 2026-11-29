"""Test data for the integration tests: a small hotel of its own (so tests never touch a real property)."""

import frappe
from frappe.utils import add_days, getdate, nowdate

PROPERTY = "Test Harbour Hotel"
DOUBLE, SUITE = "Test Double", "Test Suite"


def reset_caches():
	for doctype, name in (("HotelSuite Settings", "HotelSuite Settings"), ("Hotel Property", PROPERTY)):
		frappe.clear_document_cache(doctype, name)


def sample_hotel(business_day=None) -> str:
	"""Roles, masters, a property with four doubles and two suites, and its business date set."""
	from hotel_suite.install import create_masters, create_roles, setup_settings

	create_roles()
	create_masters()
	setup_settings()
	if not frappe.db.exists("Hotel Property", PROPERTY):
		frappe.get_doc(
			{
				"doctype": "Hotel Property",
				"property_name": PROPERTY,
				"property_code": "THH",
				"check_in_time": "14:00:00",
				"check_out_time": "12:00:00",
			}
		).insert(ignore_permissions=True)
	for name, code, rack, guests in ((DOUBLE, "TDB", 100, 3), (SUITE, "TST", 200, 4)):
		if not frappe.db.exists("Room Type", name):
			frappe.get_doc(
				{
					"doctype": "Room Type",
					"room_type_name": name,
					"type_code": code,
					"base_occupancy": 2,
					"max_adults": 3,
					"max_children": 2,
					"max_occupancy": guests,
					"rack_rate": rack,
					"extra_adult_rate": 20,
					"extra_child_rate": 10,
				}
			).insert(ignore_permissions=True)
	for number, room_type, floor in (
		("101", DOUBLE, 1),
		("102", DOUBLE, 1),
		("103", DOUBLE, 1),
		("104", DOUBLE, 1),
		("201", SUITE, 2),
		("202", SUITE, 2),
	):
		if not frappe.db.exists("Guest Room", room(number)):
			frappe.get_doc(
				{
					"doctype": "Guest Room",
					"room_number": number,
					"property": PROPERTY,
					"room_type": room_type,
					"floor": floor,
				}
			).insert(ignore_permissions=True)
	set_business_date(business_day or nowdate())
	reset_caches()
	return PROPERTY


def room(number) -> str:
	return f"THH-{number}"


def set_business_date(day):
	frappe.db.set_value("Hotel Property", PROPERTY, "current_business_date", getdate(day))
	frappe.clear_document_cache("Hotel Property", PROPERTY)


def guest(first="Test", last="Guest", **values) -> str:
	doc = frappe.get_doc(
		{
			"doctype": "Hotel Guest",
			"first_name": first,
			"last_name": last,
			"id_type": "Passport",
			"id_number": "P1234567",
			**values,
		}
	).insert(ignore_permissions=True)
	return doc.name


def book(room_type=DOUBLE, arrival=None, nights=2, number=None, **values):
	arrival = getdate(arrival or nowdate())
	doc = frappe.new_doc("Room Reservation")
	doc.update(
		{
			"property": PROPERTY,
			"guest": values.pop("guest", None) or guest(),
			"room_type": room_type,
			"arrival_date": arrival,
			"departure_date": add_days(arrival, nights),
			"room": room(number) if number else None,
			"rate_plan": values.pop("rate_plan", "Best Available Rate"),
			"adults": values.pop("adults", 2),
			**values,
		}
	)
	doc.flags.skip_confirmation = True
	doc.insert()
	return doc


def folio(reservation, window=1):
	from hotel_suite.utils.folios import get_folio

	doc = frappe.get_doc("Room Reservation", reservation) if isinstance(reservation, str) else reservation
	return get_folio(doc, window)


def settle(reservation: str, method="Cash"):
	from hotel_suite.utils import folios

	for row in folios.reservation_folios(reservation, "Open"):
		doc = frappe.get_doc("Guest Folio", row.name)
		if abs(doc.balance) >= 0.005:
			folios.post_payment(doc, method, doc.balance)

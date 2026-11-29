"""Number cards that follow the hotel's business date (not the calendar date)."""

import frappe

from hotel_suite.utils import calculations as calc
from hotel_suite.utils.housekeeping import out_of_order_rooms
from hotel_suite.utils.settings import business_date, default_property


def _today():
	frappe.has_permission("Room Reservation", "read", throw=True)
	name = default_property()
	return name, business_date(name) if name else None


@frappe.whitelist()
def occupancy_today(filters=None):
	name, today = _today()
	if not name:
		return {"value": 0, "fieldtype": "Percent"}
	rooms = frappe.db.count("Guest Room", {"property": name, "is_active": 1})
	occupied = frappe.db.count(
		"Room Reservation",
		{
			"property": name,
			"status": "Checked In",
			"arrival_date": ("<=", today),
			"departure_date": (">", today),
		},
	)
	stats = calc.occupancy_stats(rooms, len(out_of_order_rooms(name, today)), occupied, 0)
	return {"value": stats["occupancy"], "fieldtype": "Percent"}


@frappe.whitelist()
def arrivals_today(filters=None):
	name, today = _today()
	value = (
		frappe.db.count(
			"Room Reservation",
			{"property": name, "status": ("in", ("Tentative", "Confirmed")), "arrival_date": ("<=", today)},
		)
		if name
		else 0
	)
	return {"value": value, "fieldtype": "Int"}


@frappe.whitelist()
def departures_today(filters=None):
	name, today = _today()
	value = (
		frappe.db.count(
			"Room Reservation", {"property": name, "status": "Checked In", "departure_date": ("<=", today)}
		)
		if name
		else 0
	)
	return {"value": value, "fieldtype": "Int"}

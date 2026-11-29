# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

"""The front desk's day list: arrivals, departures or the guests in house on a date, with rooms, rates,
balances and requests."""

import frappe
from frappe import _
from frappe.utils import flt, getdate

from hotel_suite.utils.settings import business_date, default_property


def execute(filters=None):
	filters = frappe._dict(filters or {})
	property_name = filters.property or default_property()
	if not property_name:
		return columns(), []
	day = getdate(filters.date or business_date(property_name))
	show = filters.show or "Arrivals"
	conditions = {"property": property_name}
	if show == "Arrivals":
		conditions.update(
			{"arrival_date": day, "status": ("in", ("Tentative", "Confirmed", "Checked In", "Checked Out"))}
		)
	elif show == "Departures":
		conditions.update(
			{"departure_date": day, "status": ("in", ("Confirmed", "Checked In", "Checked Out"))}
		)
	else:
		conditions.update(
			{
				"arrival_date": ("<=", day),
				"departure_date": (">", day),
				"status": ("in", ("Checked In", "Checked Out")),
			}
		)
	stays = frappe.get_all(
		"Room Reservation",
		filters=conditions,
		fields=[
			"name",
			"status",
			"guest_name",
			"vip",
			"company",
			"room",
			"room_type",
			"arrival_date",
			"departure_date",
			"nights",
			"adults",
			"children",
			"rate_plan",
			"average_rate",
			"eta",
			"special_requests",
		],
		order_by="room asc, guest_name asc",
	)
	balances = {}
	if stays:
		for row in frappe.db.sql(
			"""select reservation, sum(balance) as balance from `tabGuest Folio`
			where reservation in %s and status = 'Open' group by reservation""",
			[tuple(s.name for s in stays)],
			as_dict=True,
		):
			balances[row.reservation] = flt(row.balance)
	for stay in stays:
		stay["reservation"] = stay.pop("name")
		stay["balance"] = balances.get(stay["reservation"], 0.0)
		stay["eta"] = str(stay.eta or "")[:5]
	summary = [
		{"label": _(show), "value": len(stays), "datatype": "Int"},
		{"label": _("Guests"), "value": sum(s.adults + s.children for s in stays), "datatype": "Int"},
		{
			"label": _("Without a Room"),
			"value": sum(1 for s in stays if not s.room),
			"datatype": "Int",
			"indicator": "Red",
		},
		{"label": _("Open Balances"), "value": sum(s.balance for s in stays), "datatype": "Currency"},
	]
	return columns(), stays, None, None, summary


def columns():
	return [
		{
			"fieldname": "reservation",
			"label": _("Reservation"),
			"fieldtype": "Link",
			"options": "Room Reservation",
			"width": 150,
		},
		{"fieldname": "status", "label": _("Status"), "fieldtype": "Data", "width": 100},
		{"fieldname": "guest_name", "label": _("Guest"), "fieldtype": "Data", "width": 160},
		{"fieldname": "vip", "label": _("VIP"), "fieldtype": "Data", "width": 60},
		{"fieldname": "room", "label": _("Room"), "fieldtype": "Link", "options": "Guest Room", "width": 90},
		{
			"fieldname": "room_type",
			"label": _("Room Type"),
			"fieldtype": "Link",
			"options": "Room Type",
			"width": 130,
		},
		{"fieldname": "arrival_date", "label": _("Arrival"), "fieldtype": "Date", "width": 100},
		{"fieldname": "departure_date", "label": _("Departure"), "fieldtype": "Date", "width": 100},
		{"fieldname": "nights", "label": _("Nights"), "fieldtype": "Int", "width": 70},
		{"fieldname": "adults", "label": _("Adults"), "fieldtype": "Int", "width": 70},
		{"fieldname": "children", "label": _("Children"), "fieldtype": "Int", "width": 80},
		{
			"fieldname": "company",
			"label": _("Company"),
			"fieldtype": "Link",
			"options": "Hotel Company",
			"width": 140,
		},
		{
			"fieldname": "rate_plan",
			"label": _("Rate Plan"),
			"fieldtype": "Link",
			"options": "Rate Plan",
			"width": 140,
		},
		{"fieldname": "average_rate", "label": _("Average Rate"), "fieldtype": "Currency", "width": 110},
		{"fieldname": "balance", "label": _("Balance"), "fieldtype": "Currency", "width": 110},
		{"fieldname": "eta", "label": _("ETA"), "fieldtype": "Data", "width": 70},
		{"fieldname": "special_requests", "label": _("Requests"), "fieldtype": "Data", "width": 200},
	]

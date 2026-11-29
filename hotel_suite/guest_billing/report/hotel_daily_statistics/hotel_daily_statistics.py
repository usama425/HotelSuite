# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

"""The hotel's daily numbers as closed by each night audit: occupancy, ADR, RevPAR, revenue, payments and the
day's movement, with the period's totals."""

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, getdate

from hotel_suite.utils import calculations as calc
from hotel_suite.utils.settings import business_date, default_property

FIELDS = [
	"name",
	"business_date",
	"occupancy_percent",
	"rooms_sold",
	"available_rooms",
	"complimentary_rooms",
	"adr",
	"revpar",
	"room_revenue",
	"other_revenue",
	"total_revenue",
	"total_payments",
	"arrivals",
	"departures",
	"no_shows",
	"cancellations",
	"in_house_guests",
]


def execute(filters=None):
	filters = frappe._dict(filters or {})
	property_name = filters.property or default_property()
	if not property_name:
		return columns(), []
	end = getdate(filters.to_date or add_days(business_date(property_name), -1))
	start = getdate(filters.from_date or add_days(end, -29))
	rows = frappe.get_all(
		"Night Audit",
		filters={"property": property_name, "docstatus": 1, "business_date": ("between", (start, end))},
		fields=FIELDS,
		order_by="business_date asc",
	)
	for row in rows:
		row["night_audit"] = row.pop("name")
	sold = sum(cint(r.rooms_sold) for r in rows)
	paid = sum(cint(r.rooms_sold) - cint(r.complimentary_rooms) for r in rows)
	available = sum(cint(r.available_rooms) for r in rows)
	room_revenue = sum(flt(r.room_revenue) for r in rows)
	summary = [
		{"label": _("Occupancy"), "value": calc.money(calc.pct(sold, available)), "datatype": "Percent"},
		{"label": _("ADR"), "value": calc.money(room_revenue / paid) if paid else 0, "datatype": "Currency"},
		{
			"label": _("RevPAR"),
			"value": calc.money(room_revenue / available) if available else 0,
			"datatype": "Currency",
		},
		{"label": _("Room Revenue"), "value": calc.money(room_revenue), "datatype": "Currency"},
		{
			"label": _("Total Revenue"),
			"value": calc.money(sum(flt(r.total_revenue) for r in rows)),
			"datatype": "Currency",
		},
	]
	chart = {
		"data": {
			"labels": [frappe.format_value(r.business_date, {"fieldtype": "Date"}) for r in rows],
			"datasets": [
				{
					"name": _("Room Revenue"),
					"values": [flt(r.room_revenue) for r in rows],
					"chartType": "bar",
				},
				{"name": _("ADR"), "values": [flt(r.adr) for r in rows], "chartType": "line"},
			],
		},
		"type": "axis-mixed",
		"colors": ["#93c5fd", "#0f766e"],
	}
	return columns(), rows, None, chart, summary


def columns():
	return [
		{"fieldname": "business_date", "label": _("Business Date"), "fieldtype": "Date", "width": 110},
		{"fieldname": "occupancy_percent", "label": _("Occupancy"), "fieldtype": "Percent", "width": 110},
		{"fieldname": "rooms_sold", "label": _("Rooms Sold"), "fieldtype": "Int", "width": 90},
		{"fieldname": "available_rooms", "label": _("To Sell"), "fieldtype": "Int", "width": 80},
		{"fieldname": "adr", "label": _("ADR"), "fieldtype": "Currency", "width": 100},
		{"fieldname": "revpar", "label": _("RevPAR"), "fieldtype": "Currency", "width": 100},
		{"fieldname": "room_revenue", "label": _("Room Revenue"), "fieldtype": "Currency", "width": 120},
		{"fieldname": "other_revenue", "label": _("Other Revenue"), "fieldtype": "Currency", "width": 120},
		{"fieldname": "total_revenue", "label": _("Total Revenue"), "fieldtype": "Currency", "width": 120},
		{"fieldname": "total_payments", "label": _("Payments"), "fieldtype": "Currency", "width": 110},
		{"fieldname": "arrivals", "label": _("Arrivals"), "fieldtype": "Int", "width": 80},
		{"fieldname": "departures", "label": _("Departures"), "fieldtype": "Int", "width": 95},
		{"fieldname": "no_shows", "label": _("No-Shows"), "fieldtype": "Int", "width": 90},
		{"fieldname": "cancellations", "label": _("Cancellations"), "fieldtype": "Int", "width": 105},
		{"fieldname": "in_house_guests", "label": _("Guests"), "fieldtype": "Int", "width": 80},
		{
			"fieldname": "night_audit",
			"label": _("Night Audit"),
			"fieldtype": "Link",
			"options": "Night Audit",
			"width": 140,
		},
	]

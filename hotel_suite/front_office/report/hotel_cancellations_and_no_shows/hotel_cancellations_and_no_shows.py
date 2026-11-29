# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

"""Cancelled and no-show bookings in a period: how far ahead they were cancelled, the revenue lost and the
fees charged or waived."""

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, getdate

from hotel_suite.utils.settings import business_date, default_property


def execute(filters=None):
	filters = frappe._dict(filters or {})
	property_name = filters.property or default_property()
	if not property_name:
		return columns(), []
	end = getdate(filters.to_date or business_date(property_name))
	start = getdate(filters.from_date or add_days(end, -30))
	statuses = (filters.status,) if filters.status in ("Cancelled", "No Show") else ("Cancelled", "No Show")
	conditions = {
		"property": property_name,
		"status": ("in", statuses),
		"cancelled_business_date": ("between", (start, end)),
	}
	if filters.booking_channel:
		conditions["booking_channel"] = filters.booking_channel
	rows = frappe.get_all(
		"Room Reservation",
		filters=conditions,
		fields=[
			"name",
			"status",
			"guest_name",
			"booking_channel",
			"rate_plan",
			"arrival_date",
			"nights",
			"estimated_total",
			"cancelled_business_date",
			"booked_on",
			"cancellation_fee",
			"fee_waived",
			"cancellation_reason",
		],
		order_by="cancelled_business_date desc",
	)
	for row in rows:
		row["reservation"] = row.pop("name")
		row["days_before_arrival"] = (getdate(row.arrival_date) - getdate(row.cancelled_business_date)).days
		row["fee_waived"] = cint(row.fee_waived)
	cancelled = [r for r in rows if r.status == "Cancelled"]
	summary = [
		{"label": _("Cancellations"), "value": len(cancelled), "datatype": "Int"},
		{"label": _("No-Shows"), "value": len(rows) - len(cancelled), "datatype": "Int"},
		{
			"label": _("Revenue Lost"),
			"value": sum(flt(r.estimated_total) for r in rows),
			"datatype": "Currency",
			"indicator": "Red",
		},
		{
			"label": _("Fees Charged"),
			"value": sum(flt(r.cancellation_fee) for r in rows),
			"datatype": "Currency",
			"indicator": "Green",
		},
		{
			"label": _("Average Notice (Days)"),
			"value": round(sum(r.days_before_arrival for r in cancelled) / len(cancelled), 1)
			if cancelled
			else 0,
			"datatype": "Float",
		},
	]
	return columns(), rows, None, None, summary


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
		{
			"fieldname": "booking_channel",
			"label": _("Channel"),
			"fieldtype": "Link",
			"options": "Booking Channel",
			"width": 140,
		},
		{
			"fieldname": "rate_plan",
			"label": _("Rate Plan"),
			"fieldtype": "Link",
			"options": "Rate Plan",
			"width": 140,
		},
		{"fieldname": "arrival_date", "label": _("Arrival"), "fieldtype": "Date", "width": 100},
		{"fieldname": "nights", "label": _("Nights"), "fieldtype": "Int", "width": 70},
		{"fieldname": "estimated_total", "label": _("Stay Value"), "fieldtype": "Currency", "width": 110},
		{
			"fieldname": "cancelled_business_date",
			"label": _("Cancelled On"),
			"fieldtype": "Date",
			"width": 110,
		},
		{
			"fieldname": "days_before_arrival",
			"label": _("Days Before Arrival"),
			"fieldtype": "Int",
			"width": 120,
		},
		{"fieldname": "cancellation_fee", "label": _("Fee"), "fieldtype": "Currency", "width": 100},
		{"fieldname": "fee_waived", "label": _("Waived"), "fieldtype": "Check", "width": 70},
		{"fieldname": "cancellation_reason", "label": _("Reason"), "fieldtype": "Data", "width": 220},
	]

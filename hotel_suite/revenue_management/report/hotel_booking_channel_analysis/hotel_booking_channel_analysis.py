# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

"""Where the business comes from: bookings, room nights, revenue, ADR, lead time, length of stay,
cancellations, no-shows and commission, by channel, rate plan, company or room type."""

from collections import defaultdict

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, getdate

from hotel_suite.utils import calculations as calc
from hotel_suite.utils.settings import business_date, default_property

GROUPS = {
	"Booking Channel": ("booking_channel", "Booking Channel"),
	"Rate Plan": ("rate_plan", "Rate Plan"),
	"Company": ("company", "Hotel Company"),
	"Room Type": ("room_type", "Room Type"),
}


def execute(filters=None):
	filters = frappe._dict(filters or {})
	property_name = filters.property or default_property()
	group_label = filters.group_by if filters.group_by in GROUPS else "Booking Channel"
	field, link = GROUPS[group_label]
	if not property_name:
		return columns(group_label, link), []
	start = getdate(filters.from_date or add_days(business_date(property_name), -30))
	end = getdate(filters.to_date or add_days(start, 60))
	stays = frappe.get_all(
		"Room Reservation",
		filters={"property": property_name, "arrival_date": ("between", (start, end))},
		fields=[
			"name",
			"status",
			"booking_channel",
			"rate_plan",
			"company",
			"room_type",
			"nights",
			"total_room_charges",
			"lead_days",
		],
	)
	commission = {
		row.name: flt(row.commission_percent)
		for row in frappe.get_all("Booking Channel", fields=["name", "commission_percent"])
	}
	groups = defaultdict(lambda: defaultdict(float))
	for stay in stays:
		key = stay.get(field) or _("(none)")
		g = groups[key]
		g["bookings"] += 1
		if stay.status == "Cancelled":
			g["cancellations"] += 1
			continue
		if stay.status == "No Show":
			g["no_shows"] += 1
			continue
		g["kept"] += 1
		g["room_nights"] += cint(stay.nights)
		g["revenue"] += flt(stay.total_room_charges)
		g["lead_days"] += cint(stay.lead_days)
		g["commission"] += flt(stay.total_room_charges) * commission.get(stay.booking_channel, 0) / 100
	data = []
	for key, g in sorted(groups.items(), key=lambda item: -item[1]["revenue"]):
		kept = g["kept"]
		data.append(
			{
				"group": key,
				"bookings": int(g["bookings"]),
				"room_nights": int(g["room_nights"]),
				"revenue": calc.money(g["revenue"]),
				"adr": calc.money(g["revenue"] / g["room_nights"]) if g["room_nights"] else 0,
				"avg_lead_days": round(g["lead_days"] / kept, 1) if kept else 0,
				"avg_stay": round(g["room_nights"] / kept, 1) if kept else 0,
				"cancellations": int(g["cancellations"]),
				"cancellation_rate": calc.money(calc.pct(g["cancellations"], g["bookings"])),
				"no_shows": int(g["no_shows"]),
				"commission": calc.money(g["commission"]),
				"net_revenue": calc.money(g["revenue"] - g["commission"]),
			}
		)
	chart = {
		"data": {
			"labels": [row["group"] for row in data],
			"datasets": [{"name": _("Room Nights"), "values": [row["room_nights"] for row in data]}],
		},
		"type": "bar",
		"colors": ["#2563eb"],
	}
	return columns(group_label, link), data, None, chart


def columns(group_label, link):
	return [
		{"fieldname": "group", "label": _(group_label), "fieldtype": "Link", "options": link, "width": 180},
		{"fieldname": "bookings", "label": _("Bookings"), "fieldtype": "Int", "width": 90},
		{"fieldname": "room_nights", "label": _("Room Nights"), "fieldtype": "Int", "width": 100},
		{"fieldname": "revenue", "label": _("Room Revenue"), "fieldtype": "Currency", "width": 120},
		{"fieldname": "adr", "label": _("ADR"), "fieldtype": "Currency", "width": 100},
		{"fieldname": "avg_lead_days", "label": _("Lead Time (Days)"), "fieldtype": "Float", "width": 120},
		{"fieldname": "avg_stay", "label": _("Length of Stay"), "fieldtype": "Float", "width": 110},
		{"fieldname": "cancellations", "label": _("Cancelled"), "fieldtype": "Int", "width": 90},
		{
			"fieldname": "cancellation_rate",
			"label": _("Cancellation Rate"),
			"fieldtype": "Percent",
			"width": 130,
		},
		{"fieldname": "no_shows", "label": _("No-Shows"), "fieldtype": "Int", "width": 90},
		{"fieldname": "commission", "label": _("Commission"), "fieldtype": "Currency", "width": 110},
		{"fieldname": "net_revenue", "label": _("Net of Commission"), "fieldtype": "Currency", "width": 130},
	]

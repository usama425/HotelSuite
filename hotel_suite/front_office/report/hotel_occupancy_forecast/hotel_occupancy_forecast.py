# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

"""Night by night: rooms to sell, rooms booked (confirmed and in house), tentative holds, occupancy, arrivals,
departures and the room revenue already on the books."""

from collections import defaultdict

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, getdate

from hotel_suite.utils import availability
from hotel_suite.utils import calculations as calc
from hotel_suite.utils.settings import business_date, default_property

MAX_DAYS = 366


def execute(filters=None):
	filters = frappe._dict(filters or {})
	property_name = filters.property or default_property()
	if not property_name:
		return columns(), []
	start = getdate(filters.from_date or business_date(property_name))
	end = getdate(filters.to_date or add_days(start, 30))
	if end < start:
		frappe.throw(_("To Date is before From Date."))
	if (end - start).days > MAX_DAYS:
		frappe.throw(_("Choose at most {0} days.").format(MAX_DAYS))
	after = add_days(end, 1)
	nights = calc.stay_nights(start, after)
	room_type = filters.room_type

	room_filters = {"property": property_name, "is_active": 1}
	if room_type:
		room_filters["room_type"] = room_type
	total = frappe.db.count("Guest Room", room_filters)
	ooo = defaultdict(int)
	for type_name, per_night in availability.out_of_order_by_type(property_name, start, after).items():
		if room_type and type_name != room_type:
			continue
		for night, count in per_night.items():
			ooo[night] += count

	type_condition = (
		"and coalesce(nullif(r.inventory_room_type, ''), r.room_type) = %(room_type)s" if room_type else ""
	)
	values = {"property": property_name, "start": start, "end": end, "after": after, "room_type": room_type}
	sold, held, revenue = defaultdict(int), defaultdict(int), defaultdict(float)
	for row in frappe.db.sql(
		f"""select n.stay_date, r.status, n.rate
		from `tabReservation Night` n join `tabRoom Reservation` r on r.name = n.parent and n.parenttype = 'Room Reservation'
		where r.property = %(property)s and r.status in ('Tentative', 'Confirmed', 'Checked In', 'Checked Out')
			and n.stay_date between %(start)s and %(end)s {type_condition}""",
		values,
		as_dict=True,
	):
		night = getdate(row.stay_date)
		if row.status == "Tentative":
			held[night] += 1
		else:
			sold[night] += 1
			revenue[night] += flt(row.rate)
	arrivals, departures = defaultdict(int), defaultdict(int)
	for row in frappe.db.sql(
		f"""select r.arrival_date, r.departure_date from `tabRoom Reservation` r
		where r.property = %(property)s and r.status in ('Tentative', 'Confirmed', 'Checked In', 'Checked Out')
			and (r.arrival_date between %(start)s and %(after)s or r.departure_date between %(start)s and %(after)s)
			{type_condition}""",
		values,
		as_dict=True,
	):
		arrivals[getdate(row.arrival_date)] += 1
		departures[getdate(row.departure_date)] += 1

	data = []
	for night in nights:
		stats = calc.occupancy_stats(total, ooo[night], sold[night], revenue[night])
		data.append(
			{
				"date": night,
				"weekday": _(calc.WEEKDAYS[night.weekday()]),
				"rooms": total,
				"out_of_order": ooo[night],
				"available": stats["available"],
				"sold": sold[night],
				"tentative": held[night],
				"free": stats["available"] - sold[night] - held[night],
				"occupancy": stats["occupancy"],
				"arrivals": arrivals[night],
				"departures": departures[night],
				"room_revenue": calc.money(revenue[night]),
				"adr": stats["adr"],
			}
		)
	chart = {
		"data": {
			"labels": [frappe.format_value(r["date"], {"fieldtype": "Date"}) for r in data],
			"datasets": [{"name": _("Occupancy %"), "values": [r["occupancy"] for r in data]}],
		},
		"type": "line",
		"colors": ["#0f766e"],
	}
	sold_total = sum(r["sold"] for r in data)
	available_total = sum(r["available"] for r in data)
	revenue_total = sum(r["room_revenue"] for r in data)
	summary = [
		{
			"label": _("Average Occupancy"),
			"value": calc.money(calc.pct(sold_total, available_total)),
			"datatype": "Percent",
		},
		{"label": _("Room Nights on the Books"), "value": sold_total, "datatype": "Int"},
		{"label": _("Room Revenue on the Books"), "value": calc.money(revenue_total), "datatype": "Currency"},
		{
			"label": _("ADR"),
			"value": calc.money(revenue_total / sold_total) if sold_total else 0,
			"datatype": "Currency",
		},
	]
	return columns(), data, None, chart, summary


def columns():
	return [
		{"fieldname": "date", "label": _("Night"), "fieldtype": "Date", "width": 110},
		{"fieldname": "weekday", "label": _("Day"), "fieldtype": "Data", "width": 90},
		{"fieldname": "rooms", "label": _("Rooms"), "fieldtype": "Int", "width": 70},
		{"fieldname": "out_of_order", "label": _("Out of Order"), "fieldtype": "Int", "width": 100},
		{"fieldname": "available", "label": _("To Sell"), "fieldtype": "Int", "width": 80},
		{"fieldname": "sold", "label": _("Booked"), "fieldtype": "Int", "width": 80},
		{"fieldname": "tentative", "label": _("Tentative"), "fieldtype": "Int", "width": 90},
		{"fieldname": "free", "label": _("Free"), "fieldtype": "Int", "width": 70},
		{"fieldname": "occupancy", "label": _("Occupancy"), "fieldtype": "Percent", "width": 110},
		{"fieldname": "arrivals", "label": _("Arrivals"), "fieldtype": "Int", "width": 80},
		{"fieldname": "departures", "label": _("Departures"), "fieldtype": "Int", "width": 95},
		{"fieldname": "room_revenue", "label": _("Room Revenue"), "fieldtype": "Currency", "width": 120},
		{"fieldname": "adr", "label": _("ADR"), "fieldtype": "Currency", "width": 100},
	]

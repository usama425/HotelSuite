# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

"""Open folios and what is still owed on them: guests in house, guests who left with a balance, and
cancellation or no-show fees not yet collected."""

import frappe
from frappe import _
from frappe.utils import cint, flt, getdate

from hotel_suite.utils.settings import business_date, default_property


def execute(filters=None):
	filters = frappe._dict(filters or {})
	property_name = filters.property or default_property()
	if not property_name:
		return columns(), []
	today = business_date(property_name)
	balance_condition = "" if cint(filters.include_settled) else "and abs(f.balance) >= 0.005"
	rows = frappe.db.sql(
		f"""select f.name as folio, f.reservation, f.folio_window, f.bill_to_name, f.total_charges, f.total_payments,
			f.balance, r.guest_name, r.room, r.status as stay_status, r.arrival_date, r.departure_date,
			(select max(t.posting_date) from `tabFolio Transaction` t where t.parent = f.name and t.parenttype = 'Guest Folio') as last_posting
		from `tabGuest Folio` f join `tabRoom Reservation` r on r.name = f.reservation
		where f.property = %s and f.status = 'Open' {balance_condition}
		order by r.status = 'Checked In' desc, f.balance desc""",
		property_name,
		as_dict=True,
	)
	for row in rows:
		row["days_open"] = (today - getdate(row.last_posting)).days if row.last_posting else 0
	in_house = sum(flt(r.balance) for r in rows if r.stay_status == "Checked In")
	others = sum(flt(r.balance) for r in rows if r.stay_status != "Checked In")
	summary = [
		{"label": _("Guests In House Owe"), "value": in_house, "datatype": "Currency"},
		{
			"label": _("Owed by Guests Not In House"),
			"value": others,
			"datatype": "Currency",
			"indicator": "Red" if others > 0.005 else "Green",
		},
		{"label": _("Open Folios"), "value": len(rows), "datatype": "Int"},
	]
	return columns(), rows, None, None, summary


def columns():
	return [
		{
			"fieldname": "folio",
			"label": _("Folio"),
			"fieldtype": "Link",
			"options": "Guest Folio",
			"width": 150,
		},
		{
			"fieldname": "reservation",
			"label": _("Reservation"),
			"fieldtype": "Link",
			"options": "Room Reservation",
			"width": 150,
		},
		{"fieldname": "guest_name", "label": _("Guest"), "fieldtype": "Data", "width": 160},
		{"fieldname": "room", "label": _("Room"), "fieldtype": "Link", "options": "Guest Room", "width": 90},
		{"fieldname": "stay_status", "label": _("Stay"), "fieldtype": "Data", "width": 100},
		{"fieldname": "folio_window", "label": _("Folio No."), "fieldtype": "Int", "width": 80},
		{"fieldname": "bill_to_name", "label": _("Bill To"), "fieldtype": "Data", "width": 160},
		{"fieldname": "arrival_date", "label": _("Arrival"), "fieldtype": "Date", "width": 100},
		{"fieldname": "departure_date", "label": _("Departure"), "fieldtype": "Date", "width": 100},
		{"fieldname": "total_charges", "label": _("Charges"), "fieldtype": "Currency", "width": 110},
		{"fieldname": "total_payments", "label": _("Payments"), "fieldtype": "Currency", "width": 110},
		{"fieldname": "balance", "label": _("Balance"), "fieldtype": "Currency", "width": 110},
		{"fieldname": "last_posting", "label": _("Last Posting"), "fieldtype": "Date", "width": 110},
		{"fieldname": "days_open", "label": _("Days Since"), "fieldtype": "Int", "width": 90},
	]

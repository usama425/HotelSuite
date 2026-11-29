# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

"""Revenue posted to folios in a period (void lines left out), by charge, charge group or business day: net,
tax, gross and each line's share of the net revenue."""

from collections import defaultdict

import frappe
from frappe import _
from frappe.utils import add_days, flt, getdate

from hotel_suite.utils import calculations as calc
from hotel_suite.utils.settings import business_date, default_property


def execute(filters=None):
	filters = frappe._dict(filters or {})
	property_name = filters.property or default_property()
	group_by = filters.group_by or "Charge Group"
	if not property_name:
		return columns(group_by), []
	end = getdate(filters.to_date or add_days(business_date(property_name), -1))
	start = getdate(filters.from_date or add_days(end, -29))
	lines = frappe.db.sql(
		"""select t.posting_date, t.charge_code, t.charge_group, t.net_amount, t.tax_amount, t.amount
		from `tabFolio Transaction` t join `tabGuest Folio` f on f.name = t.parent and t.parenttype = 'Guest Folio'
		where f.property = %s and t.entry_type = 'Charge' and t.is_void = 0 and t.posting_date between %s and %s""",
		(property_name, start, end),
		as_dict=True,
	)
	names = {c.name: c.charge_name for c in frappe.get_all("Charge Code", fields=["name", "charge_name"])}
	groups = defaultdict(lambda: {"transactions": 0, "net": 0.0, "tax": 0.0, "gross": 0.0})
	for line in lines:
		if group_by == "Charge":
			key = line.charge_code
		elif group_by == "Business Day":
			key = getdate(line.posting_date)
		else:
			key = line.charge_group or _("Other")
		g = groups[key]
		g["transactions"] += 1
		g["net"] += flt(line.net_amount)
		g["tax"] += flt(line.tax_amount)
		g["gross"] += flt(line.amount)
	total_net = sum(g["net"] for g in groups.values())
	keys = sorted(groups) if group_by == "Business Day" else sorted(groups, key=lambda k: -groups[k]["net"])
	data = [
		{
			"group": key,
			"description": names.get(key, "") if group_by == "Charge" else "",
			"transactions": groups[key]["transactions"],
			"net_amount": calc.money(groups[key]["net"]),
			"tax_amount": calc.money(groups[key]["tax"]),
			"gross_amount": calc.money(groups[key]["gross"]),
			"share": calc.money(calc.pct(groups[key]["net"], total_net)),
		}
		for key in keys
	]
	labels = [
		frappe.format_value(row["group"], {"fieldtype": "Date"})
		if group_by == "Business Day"
		else str(row["group"])
		for row in data
	]
	chart = {
		"data": {
			"labels": labels,
			"datasets": [{"name": _("Net Revenue"), "values": [row["net_amount"] for row in data]}],
		},
		"type": "bar" if group_by == "Business Day" else "donut",
	}
	summary = [
		{"label": _("Net Revenue"), "value": calc.money(total_net), "datatype": "Currency"},
		{
			"label": _("Tax"),
			"value": calc.money(sum(g["tax"] for g in groups.values())),
			"datatype": "Currency",
		},
		{
			"label": _("Gross"),
			"value": calc.money(sum(g["gross"] for g in groups.values())),
			"datatype": "Currency",
		},
	]
	return columns(group_by), data, None, chart, summary


def columns(group_by):
	group = {"fieldname": "group", "label": _(group_by), "width": 170}
	if group_by == "Charge":
		group.update({"fieldtype": "Link", "options": "Charge Code"})
	elif group_by == "Business Day":
		group.update({"fieldtype": "Date"})
	else:
		group.update({"fieldtype": "Data"})
	cols = [group]
	if group_by == "Charge":
		cols.append({"fieldname": "description", "label": _("Charge"), "fieldtype": "Data", "width": 170})
	return [
		*cols,
		{"fieldname": "transactions", "label": _("Postings"), "fieldtype": "Int", "width": 90},
		{"fieldname": "net_amount", "label": _("Net"), "fieldtype": "Currency", "width": 120},
		{"fieldname": "tax_amount", "label": _("Tax"), "fieldtype": "Currency", "width": 110},
		{"fieldname": "gross_amount", "label": _("Gross"), "fieldtype": "Currency", "width": 120},
		{"fieldname": "share", "label": _("Share of Net"), "fieldtype": "Percent", "width": 110},
	]

# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

"""Each attendant's work in a period: rooms cleaned by kind, credits, average minutes per clean and how
their rooms did at inspection."""

from collections import defaultdict

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, getdate

from hotel_suite.utils import calculations as calc
from hotel_suite.utils.settings import business_date, default_property


def execute(filters=None):
	filters = frappe._dict(filters or {})
	property_name = filters.property or default_property()
	if not property_name:
		return columns(), []
	end = getdate(filters.to_date or business_date(property_name))
	start = getdate(filters.from_date or add_days(end, -6))
	conditions = {
		"property": property_name,
		"task_date": ("between", (start, end)),
		"status": ("in", ("Done", "Inspected")),
		"attendant": ("is", "set"),
	}
	if filters.attendant:
		conditions["attendant"] = filters.attendant
	tasks = frappe.get_all(
		"Housekeeping Task",
		filters=conditions,
		fields=[
			"attendant",
			"task_type",
			"credits",
			"duration_minutes",
			"inspection_result",
			"failed_inspections",
		],
	)
	people = defaultdict(lambda: defaultdict(float))
	for task in tasks:
		p = people[task.attendant]
		p["tasks"] += 1
		p["credits"] += flt(task.credits)
		if task.task_type in ("Departure Clean", "Deep Clean"):
			p["departures"] += 1
			p["departure_minutes"] += cint(task.duration_minutes)
		elif task.task_type == "Stayover Clean":
			p["stayovers"] += 1
			p["stayover_minutes"] += cint(task.duration_minutes)
		else:
			p["other"] += 1
		if task.inspection_result == "Passed":
			p["passed"] += 1
		p["failed"] += cint(task.failed_inspections)
	data = []
	for name, p in sorted(people.items()):
		inspected = p["passed"] + p["failed"]
		data.append(
			{
				"attendant": name,
				"tasks": int(p["tasks"]),
				"departures": int(p["departures"]),
				"stayovers": int(p["stayovers"]),
				"other": int(p["other"]),
				"credits": round(p["credits"], 2),
				"departure_minutes": round(p["departure_minutes"] / p["departures"], 1)
				if p["departures"]
				else 0,
				"stayover_minutes": round(p["stayover_minutes"] / p["stayovers"], 1) if p["stayovers"] else 0,
				"passed": int(p["passed"]),
				"failed": int(p["failed"]),
				"pass_rate": calc.money(calc.pct(p["passed"], inspected)) if inspected else None,
			}
		)
	chart = {
		"data": {
			"labels": [row["attendant"] for row in data],
			"datasets": [
				{"name": _("Departure Cleans"), "values": [row["departures"] for row in data]},
				{"name": _("Stayover Cleans"), "values": [row["stayovers"] for row in data]},
			],
		},
		"type": "bar",
		"barOptions": {"stacked": 1},
		"colors": ["#ef4444", "#3b82f6"],
	}
	return columns(), data, None, chart


def columns():
	return [
		{
			"fieldname": "attendant",
			"label": _("Attendant"),
			"fieldtype": "Link",
			"options": "Housekeeping Attendant",
			"width": 160,
		},
		{"fieldname": "tasks", "label": _("Tasks Done"), "fieldtype": "Int", "width": 100},
		{"fieldname": "departures", "label": _("Departure Cleans"), "fieldtype": "Int", "width": 130},
		{"fieldname": "stayovers", "label": _("Stayover Cleans"), "fieldtype": "Int", "width": 125},
		{"fieldname": "other", "label": _("Other Tasks"), "fieldtype": "Int", "width": 100},
		{"fieldname": "credits", "label": _("Credits"), "fieldtype": "Float", "width": 90},
		{
			"fieldname": "departure_minutes",
			"label": _("Minutes per Departure"),
			"fieldtype": "Float",
			"width": 150,
		},
		{
			"fieldname": "stayover_minutes",
			"label": _("Minutes per Stayover"),
			"fieldtype": "Float",
			"width": 150,
		},
		{"fieldname": "passed", "label": _("Passed Inspection"), "fieldtype": "Int", "width": 130},
		{"fieldname": "failed", "label": _("Failed Inspection"), "fieldtype": "Int", "width": 125},
		{"fieldname": "pass_rate", "label": _("Pass Rate"), "fieldtype": "Percent", "width": 100},
	]

# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, flt, getdate

from hotel_suite.utils.rates import MAX_DERIVED_DEPTH


class RatePlan(Document):
	def validate(self):
		self.rate_code = (self.rate_code or "").strip().upper()
		if cint(self.min_stay) < 1:
			self.min_stay = 1
		if cint(self.max_stay) and cint(self.max_stay) < cint(self.min_stay):
			frappe.throw(_("The maximum stay is shorter than the minimum stay."))
		if self.valid_from and self.valid_to and getdate(self.valid_to) < getdate(self.valid_from):
			frappe.throw(_("Stays Until is before Stays From."))
		self.validate_derived()
		self.validate_rates()
		self.validate_inclusions()

	def validate_derived(self):
		if not self.derived_from:
			self.derived_adjustment = 0
			return
		if flt(self.derived_adjustment) <= -100:
			frappe.throw(_("The adjustment must be above -100%."))
		seen, name = {self.name}, self.derived_from
		for _level in range(MAX_DERIVED_DEPTH + 1):
			if not name:
				break
			if name in seen:
				frappe.throw(_("Rate plan {0} would be priced from itself.").format(self.name))
			seen.add(name)
			name = frappe.db.get_value("Rate Plan", name, "derived_from")
		else:
			frappe.throw(_("Derived rate plans can be at most {0} levels deep.").format(MAX_DERIVED_DEPTH))
		if self.rates:
			frappe.msgprint(
				_("This plan takes its rates from {0}; its own rate rows are ignored.").format(
					self.derived_from
				),
				indicator="orange",
				alert=True,
			)

	def validate_rates(self):
		for row in self.rates:
			if row.from_date and row.to_date and getdate(row.to_date) < getdate(row.from_date):
				frappe.throw(_("Rates row {0}: To is before From.").format(row.idx))
			for field in ("rate", "weekend_rate", "extra_adult", "extra_child"):
				if flt(row.get(field)) < 0:
					frappe.throw(_("Rates row {0}: prices cannot be negative.").format(row.idx))
			if cint(row.min_stay) < 0:
				frappe.throw(_("Rates row {0}: the minimum stay cannot be negative.").format(row.idx))

	def validate_inclusions(self):
		codes = []
		for row in self.inclusions:
			if flt(row.amount) < 0:
				frappe.throw(_("Inclusions row {0}: the amount cannot be negative.").format(row.idx))
			if frappe.get_cached_value("Charge Code", row.charge_code, "charge_group") == "Room":
				frappe.throw(_("Inclusions row {0}: packages cannot use a room charge.").format(row.idx))
			codes.append(row.charge_code)
		if len(codes) != len(set(codes)):
			frappe.throw(_("A package is listed twice."))

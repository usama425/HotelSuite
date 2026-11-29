# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, flt

from hotel_suite.utils.rates import policy_summary


class CancellationPolicy(Document):
	def validate(self):
		if cint(self.free_cancellation_hours) < 0 or cint(self.deposit_due_days) < 0:
			frappe.throw(_("Hours and days cannot be negative."))
		for rule, value in (
			("late_cancellation_fee", "late_cancellation_value"),
			("no_show_fee", "no_show_value"),
			("deposit_rule", "deposit_value"),
		):
			kind = self.get(rule)
			if kind == "Percent of Stay" and not 0 < flt(self.get(value)) <= 100:
				frappe.throw(
					_("{0}: enter a percentage between 0 and 100.").format(_(self.meta.get_label(rule)))
				)
			if kind == "Fixed Amount" and flt(self.get(value)) <= 0:
				frappe.throw(_("{0}: enter the amount.").format(_(self.meta.get_label(rule))))
		self.summary = policy_summary(self.as_dict())

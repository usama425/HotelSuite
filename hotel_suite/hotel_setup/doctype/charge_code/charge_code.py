# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import re

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt


class ChargeCode(Document):
	def validate(self):
		self.code = (self.code or "").strip().upper()
		if not re.fullmatch(r"[A-Z0-9\-_]{1,20}", self.code):
			frappe.throw(_("Codes can have letters, digits, dashes and underscores (at most 20)."))
		if flt(self.default_rate) < 0:
			frappe.throw(_("The default price cannot be negative."))
		taxes = [row.tax for row in self.taxes]
		if len(taxes) != len(set(taxes)):
			frappe.throw(_("A tax is listed twice."))
		if self.charge_group == "City Tax" and self.taxes:
			frappe.throw(_("City tax is not taxed itself."))

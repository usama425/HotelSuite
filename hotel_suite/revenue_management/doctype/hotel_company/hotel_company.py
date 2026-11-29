# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document


class HotelCompany(Document):
	def validate(self):
		if self.rate_plan and not frappe.db.get_value("Rate Plan", self.rate_plan, "is_active"):
			frappe.throw(_("Rate plan {0} is not active.").format(self.rate_plan))

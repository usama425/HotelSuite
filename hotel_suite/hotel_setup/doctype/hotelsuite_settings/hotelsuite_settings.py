# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint

from hotel_suite.utils.calculations import WEEKDAYS


class HotelSuiteSettings(Document):
	def validate(self):
		days = [line.strip().title() for line in (self.weekend_nights or "").splitlines() if line.strip()]
		unknown = [day for day in days if day not in WEEKDAYS]
		if unknown:
			frappe.throw(_("Unknown weekday: {0}").format(", ".join(unknown)))
		self.weekend_nights = "\n".join(days)
		for field in ("tentative_hold_days", "max_stay_nights", "online_days_ahead", "max_online_nights"):
			if cint(self.get(field)) < 0:
				frappe.throw(_("{0} cannot be negative.").format(_(self.meta.get_label(field))))
		if (
			self.city_tax_charge_code
			and frappe.db.get_value("Charge Code", self.city_tax_charge_code, "charge_group") != "City Tax"
		):
			frappe.throw(_("The city tax charge code must be in the City Tax group."))

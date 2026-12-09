# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import re

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import nowdate


class HotelProperty(Document):
	def validate(self):
		self.property_code = (self.property_code or "").strip().upper()
		if not re.fullmatch(r"[A-Z0-9]{1,8}", self.property_code):
			frappe.throw(_("The code can only have letters and digits (at most 8)."))
		if not self.current_business_date:
			self.current_business_date = nowdate()
		if (
			not self.is_new()
			and self.has_value_changed("property_code")
			and frappe.db.exists("Guest Room", {"property": self.name})
		):
			frappe.throw(_("The code is part of the room names and cannot change once rooms exist."))
		self.total_rooms = (
			frappe.db.count("Guest Room", {"property": self.name, "is_active": 1}) if not self.is_new() else 0
		)

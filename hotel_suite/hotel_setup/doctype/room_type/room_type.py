# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, flt


class RoomType(Document):
	def validate(self):
		self.type_code = (self.type_code or "").strip().upper()
		for field in ("base_occupancy", "max_adults", "max_occupancy"):
			if cint(self.get(field)) < 1:
				frappe.throw(_("{0} must be at least 1.").format(_(self.meta.get_label(field))))
		if cint(self.max_children) < 0 or cint(self.overbooking_limit) < 0:
			frappe.throw(_("Children and overbooking cannot be negative."))
		if cint(self.max_adults) > cint(self.max_occupancy):
			frappe.throw(_("Max Adults cannot be more than Max Guests."))
		if cint(self.base_occupancy) > cint(self.max_occupancy):
			frappe.throw(_("The guests included in the rate cannot be more than Max Guests."))
		for field in ("rack_rate", "extra_adult_rate", "extra_child_rate"):
			if flt(self.get(field)) < 0:
				frappe.throw(_("Prices cannot be negative."))
		if not self.is_new():
			self.total_rooms = frappe.db.count("Guest Room", {"room_type": self.name, "is_active": 1})

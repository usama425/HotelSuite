# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import get_link_to_form, getdate, nowdate


class HotelGuest(Document):
	def validate(self):
		self.first_name = (self.first_name or "").strip()
		self.last_name = (self.last_name or "").strip()
		self.full_name = " ".join(filter(None, [self.first_name, self.last_name]))
		if self.email:
			self.email = self.email.strip().lower()
			other = frappe.db.get_value(
				"Hotel Guest", {"email": self.email, "name": ("!=", self.name)}, "name"
			)
			if other:
				frappe.msgprint(
					_("Guest {0} has the same email address.").format(get_link_to_form("Hotel Guest", other)),
					indicator="orange",
					alert=True,
				)
		if self.date_of_birth and getdate(self.date_of_birth) > getdate(nowdate()):
			frappe.throw(_("The date of birth cannot be in the future."))
		if self.id_expiry and self.id_number and getdate(self.id_expiry) < getdate(nowdate()):
			frappe.msgprint(_("The guest's ID document has expired."), indicator="orange", alert=True)

	def on_update(self):
		if self.has_value_changed("full_name") and not self.is_new():
			# open bookings show the new name
			for name in frappe.get_all(
				"Room Reservation",
				filters={"guest": self.name, "status": ("in", ("Tentative", "Confirmed", "Checked In"))},
				pluck="name",
			):
				frappe.db.set_value(
					"Room Reservation", name, "guest_name", self.full_name, update_modified=False
				)

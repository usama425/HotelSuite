# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document


class HousekeepingAttendant(Document):
	def validate(self):
		if self.user:
			other = frappe.db.get_value(
				"Housekeeping Attendant", {"user": self.user, "name": ("!=", self.name)}, "name"
			)
			if other:
				frappe.throw(_("User {0} is already attendant {1}.").format(self.user, other))
			roles = set(frappe.get_roles(self.user))
			if not roles & {"Room Attendant", "Housekeeping Supervisor", "Hotel Manager", "System Manager"}:
				frappe.msgprint(
					_("Give {0} the Room Attendant role so they can open their tasks.").format(self.user),
					indicator="orange",
					alert=True,
				)

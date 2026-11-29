# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document
from frappe.utils import now_datetime

from hotel_suite.utils.settings import require_property


class LostandFoundItem(Document):
	def validate(self):
		if self.room and not self.property:
			self.property = frappe.db.get_value("Guest Room", self.room, "property")
		require_property(self)
		if self.room and not self.reservation:
			# the guest in the room, or the last one who stayed there
			self.reservation = frappe.db.get_value(
				"Guest Room", self.room, "current_reservation"
			) or frappe.db.get_value(
				"Room Reservation",
				{"room": self.room, "status": ("in", ("Checked In", "Checked Out"))},
				"name",
				order_by="checked_in_on desc",
			)
		if self.reservation and not self.guest_name:
			self.guest_name = frappe.db.get_value("Room Reservation", self.reservation, "guest_name")
		if self.status in ("Returned", "Disposed") and not self.returned_on:
			self.returned_on = now_datetime()

# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import re

import frappe
from frappe import _
from frappe.model.document import Document

from hotel_suite.utils.calculations import ACTIVE_STATUSES


class GuestRoom(Document):
	def autoname(self):
		code = frappe.db.get_value("Hotel Property", self.property, "property_code") or self.property
		self.name = f"{code}-{self.room_number.strip()}"

	def validate(self):
		self.room_number = (self.room_number or "").strip()
		if not re.fullmatch(r"[A-Za-z0-9\-]{1,10}", self.room_number):
			frappe.throw(_("Room numbers can have letters, digits and dashes (at most 10)."))
		if self.connecting_room == self.name:
			frappe.throw(_("A room cannot connect to itself."))
		if not self.is_new() and self.has_value_changed("room_type"):
			booked = frappe.db.exists(
				"Room Reservation", {"room": self.name, "status": ("in", ACTIVE_STATUSES)}
			)
			if booked:
				frappe.throw(
					_(
						"Room {0} has current or upcoming bookings ({1}). Move them before changing its type."
					).format(self.room_number, booked)
				)
		if not self.is_new() and self.has_value_changed("is_active") and not self.is_active:
			booked = frappe.db.exists(
				"Room Reservation", {"room": self.name, "status": ("in", ACTIVE_STATUSES)}
			)
			if booked:
				frappe.throw(
					_("Room {0} has current or upcoming bookings ({1}).").format(self.room_number, booked)
				)
		if not self.sort_order:
			digits = re.sub(r"\D", "", self.room_number)
			self.sort_order = int(digits) if digits else 0

	def on_update(self):
		self.update_counts()

	def on_trash(self):
		frappe.db.sql(
			"update `tabGuest Room` set connecting_room = null where connecting_room = %s", self.name
		)

	def after_delete(self):
		self.update_counts()

	def update_counts(self):
		frappe.db.set_value(
			"Hotel Property",
			self.property,
			"total_rooms",
			frappe.db.count("Guest Room", {"property": self.property, "is_active": 1}),
			update_modified=False,
		)
		for room_type in {
			self.room_type,
			self.get_doc_before_save() and self.get_doc_before_save().room_type,
		}:
			if room_type:
				frappe.db.set_value(
					"Room Type",
					room_type,
					"total_rooms",
					frappe.db.count("Guest Room", {"room_type": room_type, "is_active": 1}),
					update_modified=False,
				)

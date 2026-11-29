# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt

from hotel_suite.utils import calculations as calc
from hotel_suite.utils.notify import rooms_changed
from hotel_suite.utils.settings import business_date


class HousekeepingTask(Document):
	def validate(self):
		room = frappe.db.get_value("Guest Room", self.room, ["property", "room_type", "floor"], as_dict=True)
		if not room:
			frappe.throw(_("Room {0} not found.").format(self.room))
		self.property = room.property
		self.room_type, self.floor = room.room_type, room.floor
		if not self.task_date:
			self.task_date = business_date(self.property)
		self.validate_status()
		self.set_defaults()
		self.attendant_user = (
			frappe.db.get_value("Housekeeping Attendant", self.attendant, "user") if self.attendant else None
		)
		for row in self.minibar:
			if not flt(row.rate):
				row.rate = flt(frappe.get_cached_value("Charge Code", row.charge_code, "default_rate"))
			row.amount = calc.money(flt(row.qty) * flt(row.rate))

	def validate_status(self):
		before = self.get_doc_before_save()
		if self.is_new():
			if self.status not in ("Pending", None, ""):
				frappe.throw(_("A new task starts as Pending."))
			self.status = "Pending"
			return
		if before and before.attendant != self.attendant and not self.flags.status_change:
			from hotel_suite.utils.permissions import is_attendant_only

			if is_attendant_only():
				frappe.throw(_("Only the housekeeping supervisor can reassign rooms."))
		if before and before.status != self.status and not self.flags.status_change:
			frappe.throw(_("Use the buttons on the task (or the Housekeeping Board) to change its status."))
		if before and before.status in ("Inspected", "Cancelled") and not self.flags.status_change:
			for row in self.minibar:
				if not row.posted and row.is_new():
					frappe.throw(_("This task is closed; post minibar items from the front desk."))

	def set_defaults(self):
		from hotel_suite.utils.housekeeping import checklist_for, task_credits

		if self.is_new():
			if not flt(self.credits):
				self.credits = task_credits(self.task_type)
			if not self.checklist:
				for item in checklist_for(self.task_type):
					self.append("checklist", {"task_item": item})

	def on_update(self):
		rooms_changed(self.property, room=self.room)

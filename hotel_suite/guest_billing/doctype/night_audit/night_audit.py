# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document

from hotel_suite.utils.notify import rack_changed, rooms_changed
from hotel_suite.utils.settings import business_date, require_property


class NightAudit(Document):
	def validate(self):
		require_property(self)
		if self.docstatus == 0:
			self.business_date = business_date(self.property)
		if frappe.db.exists(
			"Night Audit",
			{
				"property": self.property,
				"business_date": self.business_date,
				"docstatus": 1,
				"name": ("!=", self.name),
			},
		):
			frappe.throw(
				_("{0} has already been closed for {1}.").format(
					self.property, frappe.format_value(self.business_date, {"fieldtype": "Date"})
				),
				title=_("Already Audited"),
			)

	def before_submit(self):
		from hotel_suite.utils.night_audit import run_audit

		run_audit(self)

	def on_submit(self):
		rack_changed(self.property, audit=self.name)
		rooms_changed(self.property)

	def before_cancel(self):
		frappe.throw(_("A night audit cannot be cancelled: the business day it closed stays closed."))

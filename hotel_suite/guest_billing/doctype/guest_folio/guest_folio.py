# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import json

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, flt

from hotel_suite.utils import calculations as calc

# what a posted line is; once saved these never change (except the void flag, through void_transaction)
LINE_FIELDS = (
	"posting_date",
	"entry_type",
	"charge_code",
	"payment_method",
	"amount",
	"net_amount",
	"tax_amount",
	"tax_detail",
	"qty",
	"rate",
	"reservation_night",
	"is_void",
)


class GuestFolio(Document):
	def validate(self):
		self.set_from_reservation()
		self.validate_lines()
		self.set_totals()
		self.title = "{} · {}".format(
			self.bill_to_name or self.reservation, _("Folio {0}").format(self.folio_window)
		)

	def set_from_reservation(self):
		reservation = frappe.db.get_value(
			"Room Reservation",
			self.reservation,
			["property", "guest", "guest_name", "room", "company"],
			as_dict=True,
		)
		if not reservation:
			frappe.throw(_("Reservation {0} not found.").format(self.reservation))
		self.property = reservation.property
		self.guest = reservation.guest
		self.room = reservation.room
		if not cint(self.folio_window):
			# a folio created by hand takes the next free number (folio 1 is opened with the booking)
			used = frappe.get_all(
				"Guest Folio", filters={"reservation": self.reservation}, pluck="folio_window"
			)
			self.folio_window = max([cint(w) for w in used] or [0]) + 1
		if self.bill_to == "Company":
			self.company = self.company or reservation.company
			if not self.company:
				frappe.throw(_("Choose the company this folio is billed to."))
			if not self.bill_to_name or self.has_value_changed("company"):
				company = frappe.db.get_value(
					"Hotel Company", self.company, ["company_name", "address", "tax_id"], as_dict=True
				)
				self.bill_to_name = company.company_name
				self.bill_to_address = self.bill_to_address or company.address
				self.tax_id = self.tax_id or company.tax_id
		else:
			self.company = None
			self.bill_to_name = self.bill_to_name or reservation.guest_name
			if not self.bill_to_address and reservation.guest:
				self.bill_to_address = frappe.db.get_value("Hotel Guest", reservation.guest, "address")

	def validate_lines(self):
		before = self.get_doc_before_save()
		old = {row.name: row for row in (before.transactions if before else [])}
		for row in self.transactions:
			saved = old.get(row.name)
			if saved:
				if not self.flags.allow_row_changes and any(
					str(row.get(f) or "") != str(saved.get(f) or "") for f in LINE_FIELDS
				):
					frappe.throw(
						_("Folio lines cannot be edited. Void them today or post a correction."),
						title=_("Line Locked"),
					)
			elif not self.flags.allow_postings:
				frappe.throw(
					_("Use Post Charge or Take Payment to add lines to a folio."), title=_("Use the Buttons")
				)
		removed = set(old) - {row.name for row in self.transactions}
		if removed and not self.flags.allow_row_changes:
			frappe.throw(_("Folio lines cannot be deleted. Void them or transfer them instead."))
		still_closed = before and before.status == "Closed" and self.status == "Closed"
		if still_closed and (removed or any(row.name not in old for row in self.transactions)):
			frappe.throw(_("Folio {0} is closed.").format(self.name))

	def set_totals(self):
		lines = []
		for row in self.transactions:
			line = row.as_dict()
			line["taxes"] = json.loads(row.tax_detail or "[]") if row.entry_type == "Charge" else []
			lines.append(line)
		totals = calc.folio_totals(lines)
		self.total_charges = totals["charges"]
		self.total_tax = totals["tax"]
		self.total_payments = totals["payments"]
		self.balance = totals["balance"]
		self.set("tax_summary", calc.tax_summary(lines))

	def on_update(self):
		from hotel_suite.utils.folios import advance_payments

		frappe.db.set_value(
			"Room Reservation",
			self.reservation,
			"deposit_paid",
			advance_payments(self.reservation),
			update_modified=False,
		)

	def on_trash(self):
		if self.transactions:
			frappe.throw(_("Folios with lines cannot be deleted."))

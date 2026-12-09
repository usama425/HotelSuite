# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import add_days, cint, date_diff, flt, formatdate, getdate, now_datetime, nowdate

from hotel_suite.utils import availability, rates
from hotel_suite.utils import calculations as calc
from hotel_suite.utils.guests import find_or_create_guest
from hotel_suite.utils.notify import rack_changed
from hotel_suite.utils.settings import business_date, get_settings, require_property

STATUS_COLORS = {
	"Tentative": "#f59e0b",
	"Confirmed": "#3b82f6",
	"Checked In": "#10b981",
	"Checked Out": "#6b7280",
	"Cancelled": "#ef4444",
	"No Show": "#a855f7",
}
OPEN_STATUSES = ("Tentative", "Confirmed")
CLOSED_STATUSES = ("Checked Out", "Cancelled", "No Show")
PRICING_FIELDS = ("rate_plan", "room_type", "adults", "children", "manual_rate", "nightly_rate")
LOCKED_WHEN_CLOSED = (
	"property",
	"guest",
	"arrival_date",
	"departure_date",
	"room_type",
	"room",
	"rate_plan",
	"adults",
	"children",
	"manual_rate",
	"nightly_rate",
	"company",
)
DATE_FIELDS = ("arrival_date", "departure_date")
NUMBER_FIELDS = ("adults", "children", "manual_rate", "nightly_rate")


class RoomReservation(Document):
	def before_insert(self):
		self.booked_on = now_datetime()
		self.booked_by = frappe.session.user
		self.manage_token = frappe.generate_hash(length=32)

	def validate(self):
		require_property(self)
		self._before = self.get_doc_before_save()
		self.validate_status()
		self.set_guest()
		self.set_rate_plan()
		self.validate_dates()
		self.validate_occupancy()
		self.validate_room()
		self.validate_inventory()
		self.set_extras()
		self.set_nights()
		self.set_policy()
		self.validate_routing()
		self.color = STATUS_COLORS.get(self.status)
		self.lead_days = calc.lead_days(self.booked_on or now_datetime(), self.arrival_date)

	# ------------------------------------------------------------ helpers
	def changed(self, *fields) -> bool:
		"""Whether any of the fields differs from the saved booking (always true for a new one)."""
		before = getattr(self, "_before", None)
		if self.is_new() or not before:
			return True
		return any(self._norm(f, self.get(f)) != self._norm(f, before.get(f)) for f in fields)

	@staticmethod
	def _norm(field, value):
		if field in DATE_FIELDS:
			return getdate(value) if value else None
		if field in NUMBER_FIELDS:
			return flt(value)
		return value or None

	# ------------------------------------------------------------ status
	def validate_status(self):
		before = self._before
		if self.is_new() or not before:
			if self.status not in OPEN_STATUSES and not self.flags.status_change:
				frappe.throw(_("A new booking starts as Tentative or Confirmed."))
			return
		if before.status != self.status:
			if not self.flags.status_change:
				frappe.throw(
					_("Use the buttons on the booking to change its status."), title=_("Status Locked")
				)
			if not calc.can_transition(calc.RESERVATION_FLOW, before.status, self.status):
				frappe.throw(_("A {0} booking cannot become {1}.").format(_(before.status), _(self.status)))
		if (
			before.status in CLOSED_STATUSES
			and not self.flags.status_change
			and self.changed(*LOCKED_WHEN_CLOSED)
		):
			frappe.throw(
				_("{0} bookings cannot be changed.").format(_(before.status)), title=_("Booking Closed")
			)
		if before.status == "Checked In" and self.status == "Checked In":
			if self.changed("arrival_date", "property"):
				frappe.throw(_("The arrival date of an in-house guest cannot change."))
			if self.changed("room", "room_type") and not self.flags.room_move:
				frappe.throw(
					_("Use Move Room to change the room of an in-house guest."), title=_("Guest In House")
				)

	# ------------------------------------------------------------ guest and plan
	def set_guest(self):
		if self.guest:
			guest = frappe.db.get_value(
				"Hotel Guest", self.guest, ["full_name", "email", "phone", "company"], as_dict=True
			)
			if not guest:
				frappe.throw(_("Guest {0} not found.").format(self.guest))
			self.guest_name = self.guest_name or guest.full_name
			self.email = self.email or guest.email
			self.phone = self.phone or guest.phone
			if not self.company and guest.company:
				self.company = guest.company
		else:
			if not (self.guest_name or "").strip():
				frappe.throw(_("Enter the guest's name."))
			self.guest = find_or_create_guest(self.guest_name, self.email, self.phone, self.company)
		if self.status in calc.ACTIVE_STATUSES and self.changed("guest") and not self.flags.ignore_blacklist:
			blocked, reason = frappe.db.get_value(
				"Hotel Guest", self.guest, ["blacklisted", "blacklist_reason"]
			)
			if cint(blocked):
				frappe.throw(
					_("{0} is on the do-not-book list: {1}").format(
						frappe.bold(self.guest_name), reason or ""
					),
					title=_("Do Not Book"),
				)

	def set_rate_plan(self):
		if not self.rate_plan:
			self.rate_plan = rates.default_rate_plan(self.company, self.booking_channel)
		if not self.rate_plan:
			frappe.throw(_("Create a Rate Plan first."), title=_("Setup Required"))
		if self.status == "Tentative" and not self.option_date:
			hold = cint(get_settings().tentative_hold_days) or 3
			self.option_date = min(getdate(add_days(nowdate(), hold)), getdate(self.arrival_date))

	# ------------------------------------------------------------ dates, guests, room
	def validate_dates(self):
		arrival, departure = getdate(self.arrival_date), getdate(self.departure_date)
		if departure <= arrival:
			frappe.throw(_("The departure must be after the arrival."))
		self.nights = date_diff(departure, arrival)
		limit = cint(get_settings().max_stay_nights) or 365
		if self.nights > limit and self.changed(*DATE_FIELDS):
			frappe.throw(_("A stay can be at most {0} nights.").format(limit))
		today = business_date(self.property)
		if (
			self.status in OPEN_STATUSES
			and self.changed("arrival_date")
			and arrival < today
			and not self.flags.ignore_business_date
		):
			frappe.throw(
				_("The arrival cannot be before the hotel's business date ({0}).").format(formatdate(today)),
				title=_("Date Passed"),
			)
		if self.status == "Checked In":
			if departure < today:
				frappe.throw(
					_("The departure cannot be before today's business date ({0}).").format(formatdate(today))
				)
			posted = [getdate(n.stay_date) for n in self.stay_nights if n.posted]
			if posted and departure <= max(posted):
				frappe.throw(
					_("Nights up to {0} are already charged, so the departure must be later.").format(
						formatdate(max(posted))
					)
				)

	def validate_occupancy(self):
		self.adults, self.children = cint(self.adults), cint(self.children)
		if self.adults < 1:
			frappe.throw(_("A booking needs at least one adult."))
		if self.children < 0:
			frappe.throw(_("The number of children cannot be negative."))
		room_type = frappe.get_cached_doc("Room Type", self.room_type)
		if not room_type.is_active and self.changed("room_type"):
			frappe.throw(_("Room type {0} is not active.").format(self.room_type))
		if self.status in OPEN_STATUSES or self.changed("adults", "children", "room_type"):
			if self.adults > cint(room_type.max_adults):
				frappe.throw(
					_("A {0} takes at most {1} adults.").format(self.room_type, room_type.max_adults)
				)
			if self.children > cint(room_type.max_children):
				frappe.throw(
					_("A {0} takes at most {1} children.").format(
						self.room_type, cint(room_type.max_children)
					)
				)
			if self.adults + self.children > cint(room_type.max_occupancy):
				frappe.throw(
					_("A {0} takes at most {1} guests.").format(self.room_type, room_type.max_occupancy)
				)

	def validate_room(self):
		if not self.room:
			self.inventory_room_type = self.room_type
			return
		room = frappe.db.get_value(
			"Guest Room", self.room, ["property", "room_type", "is_active", "room_number"], as_dict=True
		)
		if not room:
			frappe.throw(_("Room {0} not found.").format(self.room))
		if room.property != self.property:
			frappe.throw(_("Room {0} belongs to {1}.").format(room.room_number, room.property))
		if not room.is_active and self.changed("room"):
			frappe.throw(_("Room {0} is not in use.").format(room.room_number))
		self.inventory_room_type = room.room_type
		if room.room_type != self.room_type and not (self.upgrade_reason or "").strip():
			frappe.throw(
				_(
					"Room {0} is a {1}. Give a reason for the different room type, or pick a {2} room. The booked type is still charged."
				).format(room.room_number, room.room_type, self.room_type),
				title=_("Different Room Type"),
			)
		if self.status not in calc.ACTIVE_STATUSES:
			return
		if not self.changed("room", "arrival_date", "departure_date", "status", "property"):
			return
		conflicts = availability.room_conflicts(self.room, self.arrival_date, self.departure_date, self.name)
		if conflicts:
			other = conflicts[0]
			frappe.throw(
				_("Room {0} is already booked from {1} to {2} ({3}, {4}).").format(
					room.room_number,
					formatdate(other.arrival_date),
					formatdate(other.departure_date),
					other.guest_name,
					other.name,
				),
				title=_("Room Taken"),
			)
		blocks = availability.room_blocks(self.room, self.arrival_date, self.departure_date)
		if blocks:
			frappe.throw(
				_("Room {0} is out of order from {1} to {2} ({3}).").format(
					room.room_number,
					formatdate(blocks[0].from_date),
					formatdate(blocks[0].to_date),
					blocks[0].name,
				),
				title=_("Room Out of Order"),
			)

	def validate_inventory(self):
		if self.status not in calc.ACTIVE_STATUSES or self.flags.ignore_inventory:
			return
		if not self.changed("arrival_date", "departure_date", "room_type", "room", "status", "property"):
			return
		room_type = self.inventory_room_type or self.room_type
		overbooking = (
			0
			if self.flags.online
			else cint(frappe.get_cached_value("Room Type", room_type, "overbooking_limit"))
		)
		availability.check_room_type_available(
			self.property, room_type, self.arrival_date, self.departure_date, self.name, overbooking
		)

	# ------------------------------------------------------------ prices
	def set_extras(self):
		for row in self.extras:
			code = frappe.get_cached_doc("Charge Code", row.charge_code)
			if not code.is_active:
				frappe.throw(_("Extras row {0}: {1} is not active.").format(row.idx, row.charge_code))
			if flt(row.qty) <= 0:
				row.qty = 1
			if not flt(row.rate):
				row.rate = flt(code.default_rate)

	def set_nights(self):
		manual = flt(self.nightly_rate) if cint(self.manual_rate) else None
		if manual is not None and manual < 0:
			frappe.throw(_("The nightly rate cannot be negative."))
		reprice = self.is_new() or self.flags.reprice or self.changed(*PRICING_FIELDS)
		dates_changed = self.changed(*DATE_FIELDS)
		if not (reprice or dates_changed) and self.stay_nights:
			self.set_totals()
			return
		quoted = rates.quote(
			self.rate_plan,
			self.room_type,
			self.arrival_date,
			self.departure_date,
			self.adults,
			self.children,
			manual_rate=manual,
		)
		if self.status in OPEN_STATUSES and not self.flags.ignore_rate_rules:
			problems = rates.plan_problems(
				self.rate_plan,
				self.arrival_date,
				self.departure_date,
				quoted,
				booked_on=self.booked_on or now_datetime(),
				company=self.company,
				online=bool(self.flags.online),
			)
			if problems:
				frappe.throw("<br>".join(problems), title=_("Rate Plan Rules"))
		existing = {getdate(row.stay_date): row for row in self.stay_nights}
		rows = []
		for night in quoted["nights"]:
			row = existing.pop(night["night"], None)
			if row and (row.posted or not reprice):
				rows.append(row)
				continue
			values = {
				"stay_date": night["night"],
				"room_type": self.room_type,
				"rate": night["rate"] or 0,
				"package_amount": night["package_amount"],
				"posted": 0,
				"folio": None,
			}
			if row:
				row.update(values)
				rows.append(row)
			else:
				rows.append(values)
		# a charged night is history: it stays even if the dates no longer cover it
		rows += [row for row in existing.values() if row.posted]
		self.set("stay_nights", [])
		for idx, row in enumerate(sorted(rows, key=lambda r: getdate(r.get("stay_date"))), start=1):
			child = self.append("stay_nights", row)
			child.idx = idx
		self.set_totals()

	def set_totals(self):
		nights = len(self.stay_nights)
		self.total_room_charges = calc.money(sum(flt(n.rate) for n in self.stay_nights))
		extras = 0.0
		for row in self.extras:
			per_stay = flt(row.qty) * flt(row.rate)
			extras += per_stay * (nights if row.frequency == "Every Night" else 1)
		self.total_extras = calc.money(sum(flt(n.package_amount) for n in self.stay_nights) + extras)
		self.estimated_total = calc.money(flt(self.total_room_charges) + flt(self.total_extras))
		self.average_rate = calc.money(flt(self.total_room_charges) / nights) if nights else 0

	# ------------------------------------------------------------ policy and billing
	def set_policy(self):
		if self.status not in OPEN_STATUSES:
			return
		if self.is_new() or self.changed("rate_plan") or not self.cancellation_policy:
			policy = frappe.get_cached_value("Rate Plan", self.rate_plan, "cancellation_policy") or (
				get_settings().default_cancellation_policy
			)
			self.cancellation_policy = policy
			self.policy_summary = rates.policy_summary(rates.policy_dict(policy))
		if self.is_new() or self.changed(*PRICING_FIELDS, *DATE_FIELDS, "cancellation_policy"):
			terms = calc.deposit_terms(
				rates.policy_dict(self.cancellation_policy),
				[n.rate for n in self.stay_nights],
				self.booked_on or now_datetime(),
				self.arrival_date,
			)
			self.deposit_required = terms["amount"]
			self.deposit_due_date = terms["due_date"]
		if not self.guarantee and flt(self.deposit_required):
			self.guarantee = "Deposit"

	def validate_routing(self):
		seen = set()
		for row in self.routing:
			if row.charge_group in seen:
				frappe.throw(_("Billing row {0}: {1} is routed twice.").format(row.idx, _(row.charge_group)))
			seen.add(row.charge_group)
			if cint(row.folio_window) == 1:
				frappe.throw(
					_(
						"Billing row {0}: folio 1 is the guest's own folio. Send these charges to folio 2, 3 or 4."
					).format(row.idx)
				)
			if row.bill_to == "Company" and not self.company:
				frappe.throw(_("Billing row {0}: set the company to bill charges to it.").format(row.idx))

	# ------------------------------------------------------------ events
	def after_insert(self):
		from hotel_suite.utils.emails import send_booking_confirmation
		from hotel_suite.utils.folios import get_folio

		get_folio(self, 1, "Guest")
		if self.status == "Confirmed" and not self.flags.skip_confirmation:
			send_booking_confirmation(self)

	def on_update(self):
		frappe.db.sql(
			"update `tabGuest Folio` set room = %s where reservation = %s and status = 'Open'",
			(self.room, self.name),
		)
		rack_changed(self.property, reservation=self.name)

	def on_trash(self):
		if self.status in ("Checked In", "Checked Out"):
			frappe.throw(_("Stays that were checked in cannot be deleted."))
		folios = frappe.get_all("Guest Folio", filters={"reservation": self.name}, pluck="name")
		for name in folios:
			if frappe.db.count("Folio Transaction", {"parent": name, "parenttype": "Guest Folio"}):
				frappe.throw(
					_("Folio {0} has transactions. Cancel the booking instead of deleting it.").format(name)
				)
		for name in folios:
			frappe.delete_doc("Guest Folio", name, ignore_permissions=True)
		for doctype, field in (
			("Housekeeping Task", "reservation"),
			("Lost and Found Item", "reservation"),
			("Guest Room", "current_reservation"),
		):
			frappe.db.sql(
				f"update `tab{doctype}` set `{field}` = null where `{field}` = %s",  # nosec - fixed names
				self.name,
			)
		rack_changed(self.property, reservation=self.name)

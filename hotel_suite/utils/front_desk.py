"""Front desk actions on a reservation: confirm, assign a room, check in, move rooms, check out, cancel and
mark no-shows. Every action re-checks the rules on the server; the desk only offers the buttons."""

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, formatdate, getdate, now_datetime

from hotel_suite.utils import calculations as calc
from hotel_suite.utils import folios as folio_utils
from hotel_suite.utils import rates
from hotel_suite.utils.notify import rooms_changed
from hotel_suite.utils.permissions import require_roles
from hotel_suite.utils.settings import (
	business_date,
	charge_code_setting,
	get_settings,
	property_times,
)


def get_reservation(name: str, ptype: str = "write"):
	doc = frappe.get_doc("Room Reservation", name)
	doc.check_permission(ptype)
	return doc


def set_status(doc, status: str, **values):
	doc.update(values)
	doc.status = status
	doc.flags.status_change = True
	doc.save()
	return doc


# ---------------------------------------------------------------- before arrival
def confirm(name: str):
	doc = get_reservation(name)
	if doc.status != "Tentative":
		frappe.throw(_("Only tentative bookings can be confirmed."))
	# a tentative online booking was sent a "request received" email; now it gets the confirmation
	set_status(doc, "Confirmed", option_date=None, confirmation_sent=0)
	from hotel_suite.utils.emails import send_booking_confirmation

	send_booking_confirmation(doc)
	return doc


def assign_room(name: str, room: str | None, reason: str | None = None):
	"""Give a booking a room (or take it away) before arrival."""
	doc = get_reservation(name)
	if doc.status == "Checked In":
		frappe.throw(_("The guest is in house: use Move Room."))
	if doc.status not in ("Tentative", "Confirmed"):
		frappe.throw(_("Rooms can only be assigned to tentative or confirmed bookings."))
	doc.room = room or None
	if room and frappe.db.get_value("Guest Room", room, "room_type") != doc.room_type:
		doc.upgrade_reason = (reason or doc.upgrade_reason or "").strip() or None
	doc.save()
	return doc


def rack_move(name: str, room: str, arrival_date=None, reason: str | None = None):
	"""Drop on the room rack: a new room (and, before arrival, new dates with the same number of nights)."""
	doc = get_reservation(name)
	if doc.status == "Checked In":
		if arrival_date and getdate(arrival_date) != getdate(doc.arrival_date):
			frappe.throw(_("In-house guests keep their dates. Drag up or down to move them to another room."))
		if room == doc.room:
			return doc
		return move_room(name, room, reason or _("Moved on the Room Rack"))
	if doc.status not in ("Tentative", "Confirmed"):
		frappe.throw(_("Only upcoming and in-house stays can be moved."))
	if arrival_date and getdate(arrival_date) != getdate(doc.arrival_date):
		nights = calc.stay_nights(doc.arrival_date, doc.departure_date)
		doc.arrival_date = getdate(arrival_date)
		doc.departure_date = add_days(getdate(arrival_date), len(nights))
	doc.room = room
	if frappe.db.get_value("Guest Room", room, "room_type") != doc.room_type and not doc.upgrade_reason:
		doc.upgrade_reason = reason or _("Changed on the Room Rack")
	doc.save()
	return doc


# ---------------------------------------------------------------- arrival
def check_in(
	name: str, room: str | None = None, guest_details: dict | None = None, upgrade_reason: str | None = None
):
	doc = get_reservation(name)
	if doc.status not in ("Tentative", "Confirmed"):
		frappe.throw(_("A {0} booking cannot be checked in.").format(_(doc.status)))
	today = business_date(doc.property)
	arrival = getdate(doc.arrival_date)
	if arrival > today:
		frappe.throw(
			_("This booking arrives on {0}. Change its arrival date to check the guest in today.").format(
				formatdate(arrival)
			),
			title=_("Not Today"),
		)
	if arrival < today:
		frappe.throw(
			_("The arrival date ({0}) has passed. Change it to today to check the guest in.").format(
				formatdate(arrival)
			),
			title=_("Arrival Date Passed"),
		)
	settings = get_settings()
	if room:
		doc.room = room
	if doc.room and (upgrade_reason or "").strip():
		doc.upgrade_reason = upgrade_reason.strip()[:140]
	if not doc.room:
		frappe.throw(_("Assign a room first."), title=_("No Room"))
	state = frappe.db.get_value(
		"Guest Room",
		doc.room,
		["room_number", "occupancy_status", "current_reservation", "housekeeping_status", "service_status"],
		as_dict=True,
	)
	if state.occupancy_status == "Occupied" and state.current_reservation != doc.name:
		frappe.throw(_("Room {0} is still occupied.").format(state.room_number), title=_("Room Occupied"))
	if state.service_status == "Out of Order":
		frappe.throw(_("Room {0} is out of order.").format(state.room_number))
	if not calc.room_ready(state.housekeeping_status, cint(settings.inspection_required)):
		frappe.throw(
			_("Room {0} is not ready yet ({1}). Choose another room or ask housekeeping.").format(
				state.room_number, _(state.housekeeping_status)
			),
			title=_("Room Not Ready"),
		)
	guest = frappe.get_doc("Hotel Guest", doc.guest)
	if guest_details:
		changed = False
		for field in ("id_type", "id_number", "id_country", "id_expiry", "nationality", "address", "country"):
			if guest_details.get(field):
				guest.set(field, guest_details[field])
				changed = True
		if changed:
			guest.flags.ignore_permissions = True
			guest.save()
	if cint(settings.require_id_at_check_in) and not (guest.id_type and guest.id_number):
		frappe.throw(_("Record the guest's ID document to check them in."), title=_("ID Needed"))
	if cint(settings.require_deposit_at_check_in):
		paid = folio_utils.advance_payments(doc.name)
		if flt(doc.deposit_required) - paid > 0.005:
			frappe.throw(
				_("The deposit of {0} has not been paid ({1} received).").format(
					frappe.format_value(doc.deposit_required, {"fieldtype": "Currency"}),
					frappe.format_value(paid, {"fieldtype": "Currency"}),
				),
				title=_("Deposit Due"),
			)
	set_status(
		doc,
		"Checked In",
		checked_in_on=now_datetime(),
		checked_in_by=frappe.session.user,
		option_date=None,
	)
	frappe.db.set_value(
		"Guest Room",
		doc.room,
		{"occupancy_status": "Occupied", "current_reservation": doc.name, "current_guest": doc.guest_name},
	)
	rooms_changed(doc.property, room=doc.room)
	return doc


def move_room(name: str, new_room: str, reason: str, charge_new_type: int = 0):
	"""Move an in-house guest; the old room is left dirty for housekeeping."""
	from hotel_suite.utils.housekeeping import ensure_departure_clean

	doc = get_reservation(name)
	if doc.status != "Checked In":
		frappe.throw(_("Only in-house guests are moved. Change the room on the booking instead."))
	if not (reason or "").strip():
		frappe.throw(_("Give the reason for the move."))
	if new_room == doc.room:
		frappe.throw(_("The guest is already in that room."))
	state = frappe.db.get_value(
		"Guest Room",
		new_room,
		["room_number", "room_type", "property", "occupancy_status", "housekeeping_status", "service_status"],
		as_dict=True,
	)
	if not state or state.property != doc.property:
		frappe.throw(_("Choose a room of {0}.").format(doc.property))
	if state.occupancy_status == "Occupied":
		frappe.throw(_("Room {0} is occupied.").format(state.room_number))
	if state.service_status == "Out of Order":
		frappe.throw(_("Room {0} is out of order.").format(state.room_number))
	if not calc.room_ready(state.housekeeping_status, cint(get_settings().inspection_required)):
		frappe.throw(
			_("Room {0} is not ready ({1}).").format(state.room_number, _(state.housekeeping_status))
		)
	old_room = doc.room
	doc.append(
		"room_moves",
		{
			"moved_on": now_datetime(),
			"from_room": old_room,
			"to_room": new_room,
			"reason": reason.strip()[:140],
			"moved_by": frappe.session.user,
		},
	)
	doc.room = new_room
	if cint(charge_new_type):
		doc.room_type = state.room_type
		doc.upgrade_reason = None
	elif state.room_type != doc.room_type:
		doc.upgrade_reason = doc.upgrade_reason or reason.strip()[:140]
	doc.flags.room_move = True
	doc.save()
	today = business_date(doc.property)
	frappe.db.set_value(
		"Guest Room",
		old_room,
		{
			"occupancy_status": "Vacant",
			"housekeeping_status": "Dirty",
			"current_reservation": None,
			"current_guest": None,
		},
	)
	frappe.db.set_value(
		"Guest Room",
		new_room,
		{"occupancy_status": "Occupied", "current_reservation": doc.name, "current_guest": doc.guest_name},
	)
	ensure_departure_clean(old_room, today, note=_("Guest moved to room {0}").format(state.room_number))
	rooms_changed(doc.property, room=old_room)
	return doc


# ---------------------------------------------------------------- departure
def post_due_charges(name: str) -> dict:
	"""Charges a departing guest still owes: nights before today, or the first night of a same-day stay."""
	from hotel_suite.utils.night_audit import post_stay_night

	doc = get_reservation(name)
	if doc.status != "Checked In":
		frappe.throw(_("The guest is not in house."))
	today = business_date(doc.property)
	due = calc.nights_to_post_at_check_out([n.as_dict() for n in doc.stay_nights], doc.arrival_date, today)
	posted = 0
	for night in due:
		posted += post_stay_night(doc, night, posting_date=today)
	return {"posted": posted, "folios": folio_utils.reservation_folios(doc.name, "Open")}


def check_out(name: str) -> dict:
	from hotel_suite.utils.emails import send_folios
	from hotel_suite.utils.guests import update_company_history, update_guest_history
	from hotel_suite.utils.housekeeping import ensure_departure_clean

	doc = get_reservation(name)
	if doc.status != "Checked In":
		frappe.throw(_("Only in-house guests can be checked out."))
	today = business_date(doc.property)
	due = calc.nights_to_post_at_check_out([n.as_dict() for n in doc.stay_nights], doc.arrival_date, today)
	if due:
		frappe.throw(
			_("Nights still to charge: {0}. Post the remaining charges first.").format(
				", ".join(formatdate(d) for d in due)
			),
			title=_("Charges Due"),
		)
	open_folios = folio_utils.reservation_folios(doc.name, "Open")
	unsettled = [f for f in open_folios if abs(flt(f.balance)) >= 0.005]
	if unsettled:
		frappe.throw(
			_("Settle the folios first: {0}").format(
				", ".join(
					"{} ({})".format(f.name, frappe.format_value(f.balance, {"fieldtype": "Currency"}))
					for f in unsettled
				)
			),
			title=_("Balance Due"),
		)
	departure = calc.check_out_departure(doc.arrival_date, doc.departure_date, today)
	early = departure < getdate(doc.departure_date)
	doc.departure_date = departure
	set_status(
		doc,
		"Checked Out",
		checked_out_on=now_datetime(),
		checked_out_by=frappe.session.user,
		early_departure=int(early),
	)
	closed = []
	for folio in open_folios:
		folio_doc = frappe.get_doc("Guest Folio", folio.name)
		folio_utils.close_folio(folio_doc)
		if folio_doc.invoice_no:
			closed.append(folio_doc.name)
	frappe.db.set_value(
		"Guest Room",
		doc.room,
		{
			"occupancy_status": "Vacant",
			"housekeeping_status": "Dirty",
			"current_reservation": None,
			"current_guest": None,
		},
	)
	ensure_departure_clean(doc.room, today, note=_("Checked out"))
	update_guest_history(doc.guest)
	update_company_history(doc.company)
	if cint(get_settings().email_folio_on_check_out):
		send_folios(doc, closed)
	rooms_changed(doc.property, room=doc.room)
	return {"early": early, "folios": closed}


# ---------------------------------------------------------------- cancellation and no-show
def cancellation_quote(name: str) -> dict:
	doc = get_reservation(name, "read")
	fee = 0.0
	if doc.status == "Confirmed":
		check_in_time, _check_out = property_times(doc.property)
		fee = calc.cancellation_fee(
			rates.policy_dict(doc.cancellation_policy),
			doc.arrival_date,
			check_in_time,
			now_datetime(),
			[n.rate for n in doc.stay_nights],
		)
	return {"fee": fee, "policy": doc.policy_summary, "paid": folio_utils.advance_payments(doc.name)}


def post_fee(doc, amount: float, description: str):
	if not flt(amount):
		return None
	code = charge_code_setting("cancellation_charge_code", "Cancellation and No-Show Fees")
	group = frappe.get_cached_value("Charge Code", code, "charge_group")
	folio = folio_utils.routed_folio(doc, group)
	return folio_utils.post_charge(
		folio, code, amount, qty=1, rate=amount, description=description, source="Cancellation"
	)


def cancel(name: str, reason: str, waive_fee: int = 0) -> dict:
	from hotel_suite.utils.emails import send_cancellation

	doc = get_reservation(name)
	if doc.status not in ("Tentative", "Confirmed"):
		frappe.throw(_("A {0} booking cannot be cancelled.").format(_(doc.status)))
	if not (reason or "").strip():
		frappe.throw(_("Give the reason for the cancellation."))
	fee = cancellation_quote(name)["fee"] if doc.status == "Confirmed" else 0.0
	if fee and cint(waive_fee):
		require_roles(action=_("waive cancellation fees"))
	charged = 0.0 if cint(waive_fee) else fee
	set_status(
		doc,
		"Cancelled",
		cancelled_on=now_datetime(),
		cancelled_business_date=business_date(doc.property),
		cancellation_reason=reason.strip(),
		cancellation_fee=charged,
		fee_waived=int(bool(fee and cint(waive_fee))),
	)
	post_fee(doc, charged, _("Cancellation fee ({0})").format(doc.name))
	send_cancellation(doc, charged)
	return {"fee": charged}


def mark_no_show(name: str, waive_fee: int = 0, by_audit: bool = False) -> dict:
	doc = get_reservation(name) if not by_audit else frappe.get_doc("Room Reservation", name)
	if doc.status != "Confirmed":
		frappe.throw(_("Only confirmed bookings can be marked as no-show."))
	if getdate(doc.arrival_date) > business_date(doc.property):
		frappe.throw(_("The guest is not due yet."))
	if cint(waive_fee):
		require_roles(action=_("waive no-show fees"))
	fee = (
		0.0
		if cint(waive_fee)
		else calc.no_show_fee(rates.policy_dict(doc.cancellation_policy), [n.rate for n in doc.stay_nights])
	)
	doc.flags.ignore_permissions = by_audit
	set_status(
		doc,
		"No Show",
		cancelled_on=now_datetime(),
		cancelled_business_date=business_date(doc.property),
		cancellation_reason=_("Did not arrive"),
		cancellation_fee=fee,
		fee_waived=int(bool(cint(waive_fee))),
	)
	post_fee(doc, fee, _("No-show fee ({0})").format(doc.name))
	return {"fee": fee}

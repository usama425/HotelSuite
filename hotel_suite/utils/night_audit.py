"""The night audit closes a business day.

In order it: releases tentative holds and marks confirmed guests who did not arrive as no-shows (with the
policy's fee); extends or stops on guests who should have left; posts the night's room charge, packages,
extras and city tax to each in-house guest's folios (following their billing instructions); records the day's
occupancy, ADR, RevPAR, revenue and payments; prepares housekeeping for the next day; and moves the hotel's
business date on. It runs inside the Night Audit's submit, so it either completes or changes nothing.
"""

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, formatdate, getdate, now_datetime

from hotel_suite.utils import calculations as calc
from hotel_suite.utils import folios as folio_utils
from hotel_suite.utils.settings import business_date, charge_code_setting, get_settings


# ---------------------------------------------------------------- posting one night
def post_stay_night(reservation, night, posting_date=None) -> int:
	"""Post one night of a stay. Returns the number of lines posted (0 if it was already posted)."""
	night = getdate(night)
	row = next((n for n in reservation.stay_nights if getdate(n.stay_date) == night), None)
	if not row or cint(row.posted):
		return 0
	settings = get_settings()
	room_code = charge_code_setting("room_charge_code", "Room Charge")
	plan = frappe.get_cached_doc("Rate Plan", reservation.rate_plan)
	split = calc.split_night(
		row.rate, [i.as_dict() for i in plan.inclusions], reservation.adults, reservation.children
	)
	posting_date = getdate(posting_date or night)
	room_number = (
		frappe.db.get_value("Guest Room", reservation.room, "room_number") if reservation.room else ""
	)
	night_text = formatdate(night)
	cache, count = {}, 0

	def folio_for(charge_code):
		return folio_utils.routed_folio(
			reservation, frappe.get_cached_value("Charge Code", charge_code, "charge_group"), cache
		)

	def name_of(charge_code):
		return frappe.get_cached_value("Charge Code", charge_code, "charge_name") or charge_code

	room_folio = folio_for(room_code)
	if flt(split["room"]) or not split["packages"]:
		folio_utils.post_charge(
			room_folio,
			room_code,
			split["room"],
			qty=1,
			rate=split["room"],
			description=_("Room {0}, night of {1}").format(room_number, night_text),
			source="Night Audit",
			posting_date=posting_date,
			reservation_night=row.name,
			save=False,
		)
		count += 1
	for package in split["packages"]:
		folio_utils.post_charge(
			folio_for(package["charge_code"]),
			package["charge_code"],
			package["amount"],
			qty=1,
			rate=package["amount"],
			description=_("{0}, night of {1}").format(name_of(package["charge_code"]), night_text),
			source="Night Audit",
			posting_date=posting_date,
			save=False,
		)
		count += 1
	for extra in reservation.extras:
		qty = calc.extra_qty_due(extra.as_dict(), night)
		if not qty:
			continue
		folio_utils.post_charge(
			folio_for(extra.charge_code),
			extra.charge_code,
			qty=qty,
			rate=extra.rate,
			description=_("{0}, night of {1}").format(name_of(extra.charge_code), night_text),
			source="Night Audit",
			posting_date=posting_date,
			save=False,
		)
		extra.posted_until = night
		frappe.db.set_value("Reservation Extra", extra.name, "posted_until", night, update_modified=False)
		count += 1
	city_code = settings.city_tax_charge_code
	if flt(settings.city_tax_amount) and city_code:
		amount = calc.city_tax(
			settings.city_tax_amount, settings.city_tax_basis, reservation.adults, reservation.children
		)
		if amount:
			folio_utils.post_charge(
				folio_for(city_code),
				city_code,
				amount,
				qty=1,
				rate=amount,
				description=_("{0}, night of {1}").format(name_of(city_code), night_text),
				source="Night Audit",
				posting_date=posting_date,
				save=False,
			)
			count += 1
	for folio in cache.values():
		folio_utils.save_folio(folio)
	row.posted, row.folio = 1, room_folio.name
	frappe.db.set_value(
		"Reservation Night", row.name, {"posted": 1, "folio": room_folio.name}, update_modified=False
	)
	return count


# ---------------------------------------------------------------- what the audit will meet
def pending_arrivals(property_name: str, day) -> list:
	return frappe.get_all(
		"Room Reservation",
		filters={
			"property": property_name,
			"status": ("in", ("Tentative", "Confirmed")),
			"arrival_date": ("<=", getdate(day)),
		},
		fields=["name", "guest_name", "status", "arrival_date", "room"],
		order_by="arrival_date asc",
	)


def due_departures(property_name: str, day) -> list:
	return frappe.get_all(
		"Room Reservation",
		filters={"property": property_name, "status": "Checked In", "departure_date": ("<=", getdate(day))},
		fields=["name", "guest_name", "departure_date", "room"],
		order_by="departure_date asc",
	)


def in_house(property_name: str, day) -> list:
	day = getdate(day)
	return frappe.get_all(
		"Room Reservation",
		filters={
			"property": property_name,
			"status": "Checked In",
			"arrival_date": ("<=", day),
			"departure_date": (">", day),
		},
		pluck="name",
	)


def _too_early_message(why: str, day) -> str:
	if why == "future":
		return _("Business date {0} has not started yet.").format(formatdate(day))
	return _("Today's business day can be closed from {0}.").format(
		str(get_settings().earliest_audit_time or "")[:5]
	)


def preview(property_name: str) -> dict:
	"""Pre-audit checks: what will stop the audit and what it will do."""
	settings = get_settings()
	day = business_date(property_name)
	allowed, why = calc.audit_allowed(day, now_datetime(), settings.earliest_audit_time)
	arrivals = pending_arrivals(property_name, day)
	departures = due_departures(property_name, day)
	staying = in_house(property_name, day)
	blocking, warnings = [], []
	if not allowed:
		blocking.append(_too_early_message(why, day))
	tentative = [a for a in arrivals if a.status == "Tentative"]
	confirmed = [a for a in arrivals if a.status == "Confirmed"]
	if tentative:
		warnings.append(_("{0} tentative holds will be released.").format(len(tentative)))
	if confirmed:
		if cint(settings.auto_no_show):
			warnings.append(
				_("{0} arrivals will be marked as no-show and charged the policy's fee.").format(
					len(confirmed)
				)
			)
		else:
			blocking.append(
				_(
					"{0} arrivals are not checked in. Check them in, cancel them or mark them as no-show."
				).format(len(confirmed))
			)
	if departures:
		if settings.due_out_action == "Extend Their Stay by One Night":
			warnings.append(_("{0} guests due out will be extended by one night.").format(len(departures)))
		else:
			blocking.append(
				_("{0} guests due out are still in house. Check them out or extend their stay.").format(
					len(departures)
				)
			)
	unsettled = frappe.db.sql(
		"""select f.name, f.balance, r.guest_name, r.status from `tabGuest Folio` f
		join `tabRoom Reservation` r on r.name = f.reservation
		where r.property = %s and f.status = 'Open' and r.status in ('Checked Out', 'Cancelled', 'No Show')
			and abs(f.balance) >= 0.005""",
		property_name,
		as_dict=True,
	)
	if unsettled:
		warnings.append(
			_("{0} folios of guests who are not in house still have a balance.").format(len(unsettled))
		)
	return {
		"property": property_name,
		"business_date": day,
		"next_business_date": add_days(day, 1),
		"can_run": not blocking,
		"blocking": blocking,
		"warnings": warnings,
		"arrivals": arrivals,
		"departures": departures,
		"in_house": len(staying),
		"unsettled_folios": unsettled,
	}


# ---------------------------------------------------------------- the audit
def run_audit(audit):
	from hotel_suite.utils import front_desk
	from hotel_suite.utils.housekeeping import generate_tasks, refresh_room_service_status

	settings = get_settings()
	property_name = audit.property
	day = business_date(property_name)
	if getdate(audit.business_date) != day:
		frappe.throw(
			_("The business date of {0} is now {1}. Create a new night audit.").format(
				property_name, formatdate(day)
			),
			title=_("Out of Date"),
		)
	if audit.audit_mode != "Automatic":
		allowed, why = calc.audit_allowed(day, now_datetime(), settings.earliest_audit_time)
		if not allowed:
			frappe.throw(_too_early_message(why, day), title=_("Too Early"))
	log = []

	# 1. guests who did not arrive
	for row in pending_arrivals(property_name, day):
		if row.status == "Tentative":
			front_desk.cancel(row.name, _("Tentative hold released by the night audit"))
			log.append(_("Released tentative hold {0} ({1})").format(row.name, row.guest_name))
		elif cint(settings.auto_no_show):
			fee = front_desk.mark_no_show(row.name, by_audit=True)["fee"]
			log.append(_("No-show {0} ({1}), fee {2}").format(row.name, row.guest_name, fee))
		else:
			frappe.throw(
				_(
					"{0} ({1}) has not been checked in. Check the guest in, cancel the booking or mark it as no-show."
				).format(row.name, row.guest_name),
				title=_("Arrival Pending"),
			)

	# 2. guests who should have left
	departures = due_departures(property_name, day)
	if departures and settings.due_out_action != "Extend Their Stay by One Night":
		frappe.throw(
			_("Guests due out are still in house: {0}. Check them out or extend their stay.").format(
				", ".join(f"{d.guest_name} ({d.name})" for d in departures)
			),
			title=_("Departures Pending"),
		)
	for row in departures:
		stay = frappe.get_doc("Room Reservation", row.name)
		stay.departure_date = add_days(day, 1)
		stay.flags.ignore_permissions = True
		stay.save()
		log.append(_("Extended {0} ({1}) by one night").format(row.name, row.guest_name))

	# 3. the night's charges
	nights = charges = 0
	for name in in_house(property_name, day):
		stay = frappe.get_doc("Room Reservation", name)
		due = sorted(
			getdate(n.stay_date)
			for n in stay.stay_nights
			if not cint(n.posted) and getdate(n.stay_date) <= day
		)
		for night in due:
			posted = post_stay_night(stay, night, posting_date=day)
			charges += posted
			nights += 1 if posted else 0

	# 4. the day's figures
	audit.update(day_statistics(property_name, day))
	audit.room_nights_posted = nights
	audit.charges_posted = charges

	# 5. the next day
	next_day = add_days(day, 1)
	if cint(settings.mark_occupied_rooms_dirty):
		occupied = frappe.get_all(
			"Guest Room",
			filters={"property": property_name, "is_active": 1, "occupancy_status": "Occupied"},
			pluck="name",
		)
		for room in occupied:
			frappe.db.set_value("Guest Room", room, "housekeeping_status", "Dirty")
	frappe.db.set_value(
		"Hotel Property", property_name, {"current_business_date": next_day, "last_night_audit": audit.name}
	)
	refresh_room_service_status(property_name, next_day)
	unfinished = frappe.get_all(
		"Housekeeping Task",
		filters={
			"property": property_name,
			"task_date": ("<=", day),
			"status": ("in", ("Pending", "In Progress")),
		},
		pluck="name",
	)
	for task in unfinished:
		frappe.db.set_value("Housekeeping Task", task, "status", "Cancelled")
	if unfinished:
		log.append(_("{0} unfinished housekeeping tasks closed").format(len(unfinished)))
	if cint(settings.create_housekeeping_tasks):
		created = generate_tasks(property_name, next_day)
		log.append(_("{0} housekeeping tasks created for {1}").format(created, formatdate(next_day)))
	audit.next_business_date = next_day
	audit.audited_by = frappe.session.user
	log.insert(0, _("Posted {0} room nights ({1} lines)").format(nights, charges))
	audit.audit_log = "\n".join(log)


def day_statistics(property_name: str, day) -> dict:
	"""Occupancy, movement, revenue and payments of a business day."""
	day = getdate(day)
	total_rooms = frappe.db.count("Guest Room", {"property": property_name, "is_active": 1})
	out_of_order = len(
		set(
			frappe.db.sql_list(
				"""select b.room from `tabRoom Block` b join `tabGuest Room` r on r.name = b.room
				where r.property = %s and r.is_active = 1 and b.status in ('Active', 'Completed')
					and b.block_type = 'Out of Order' and b.from_date <= %s and b.to_date >= %s""",
				(property_name, day, day),
			)
		)
	)
	staying = frappe.db.sql(
		"""select name, adults, children from `tabRoom Reservation`
		where property = %s and status in ('Checked In', 'Checked Out') and arrival_date <= %s and departure_date > %s""",
		(property_name, day, day),
		as_dict=True,
	)
	complimentary = frappe.db.sql(
		"""select count(*) from `tabReservation Night` n join `tabRoom Reservation` r on r.name = n.parent
		where n.parenttype = 'Room Reservation' and r.property = %s and r.status in ('Checked In', 'Checked Out')
			and n.stay_date = %s and n.rate = 0""",
		(property_name, day),
	)[0][0]

	def count(sql, values):
		return cint(frappe.db.sql(sql, values)[0][0])

	arrivals = count(
		"""select count(*) from `tabRoom Reservation` where property = %s and arrival_date = %s
		and status in ('Checked In', 'Checked Out')""",
		(property_name, day),
	)
	walk_ins = count(
		"""select count(*) from `tabRoom Reservation` r join `tabBooking Channel` c on c.name = r.booking_channel
		where r.property = %s and r.arrival_date = %s and r.status in ('Checked In', 'Checked Out')
			and c.channel_type = 'Walk-in'""",
		(property_name, day),
	)
	departures = count(
		"""select count(*) from `tabRoom Reservation` where property = %s and departure_date = %s
		and status = 'Checked Out'""",
		(property_name, day),
	)
	early = count(
		"""select count(*) from `tabRoom Reservation` where property = %s and departure_date = %s
		and status = 'Checked Out' and early_departure = 1""",
		(property_name, day),
	)
	no_shows = count(
		"""select count(*) from `tabRoom Reservation` where property = %s and status = 'No Show'
		and cancelled_business_date = %s""",
		(property_name, day),
	)
	cancellations = count(
		"""select count(*) from `tabRoom Reservation` where property = %s and status = 'Cancelled'
		and cancelled_business_date = %s""",
		(property_name, day),
	)
	revenue = frappe.db.sql(
		"""select t.charge_code, t.charge_group, count(*) as transactions, sum(t.net_amount) as net_amount,
			sum(t.tax_amount) as tax_amount, sum(t.amount) as gross_amount
		from `tabFolio Transaction` t join `tabGuest Folio` f on f.name = t.parent and t.parenttype = 'Guest Folio'
		where f.property = %s and t.posting_date = %s and t.is_void = 0 and t.entry_type = 'Charge'
		group by t.charge_code, t.charge_group order by t.charge_group, t.charge_code""",
		(property_name, day),
		as_dict=True,
	)
	payments = frappe.db.sql(
		"""select t.payment_method, count(*) as transactions, sum(t.amount) as amount
		from `tabFolio Transaction` t join `tabGuest Folio` f on f.name = t.parent and t.parenttype = 'Guest Folio'
		where f.property = %s and t.posting_date = %s and t.is_void = 0 and t.entry_type = 'Payment'
		group by t.payment_method order by t.payment_method""",
		(property_name, day),
		as_dict=True,
	)
	room_revenue = sum(flt(r.net_amount) for r in revenue if r.charge_group == "Room")
	other_revenue = sum(flt(r.net_amount) for r in revenue if r.charge_group != "Room")
	ledger = frappe.db.sql(
		"select sum(balance) from `tabGuest Folio` where property = %s and status = 'Open'", property_name
	)[0][0]
	stats = calc.occupancy_stats(total_rooms, out_of_order, len(staying), room_revenue, complimentary)
	return {
		"total_rooms": total_rooms,
		"out_of_order_rooms": out_of_order,
		"available_rooms": stats["available"],
		"rooms_sold": len(staying),
		"complimentary_rooms": cint(complimentary),
		"in_house_guests": sum(cint(s.adults) + cint(s.children) for s in staying),
		"occupancy_percent": stats["occupancy"],
		"adr": stats["adr"],
		"revpar": stats["revpar"],
		"arrivals": arrivals,
		"walk_ins": walk_ins,
		"departures": departures,
		"early_departures": early,
		"no_shows": no_shows,
		"cancellations": cancellations,
		"room_revenue": calc.money(room_revenue),
		"other_revenue": calc.money(other_revenue),
		"total_revenue": calc.money(room_revenue + other_revenue),
		"total_tax": calc.money(sum(flt(r.tax_amount) for r in revenue)),
		"total_payments": calc.money(sum(flt(p.amount) for p in payments)),
		"guest_ledger_balance": calc.money(ledger or 0),
		"revenue_lines": [
			{
				"charge_code": r.charge_code,
				"charge_group": r.charge_group,
				"transactions": cint(r.transactions),
				"net_amount": calc.money(r.net_amount),
				"tax_amount": calc.money(r.tax_amount),
				"gross_amount": calc.money(r.gross_amount),
			}
			for r in revenue
		],
		"payment_lines": [
			{
				"payment_method": p.payment_method,
				"payment_type": frappe.db.get_value("Hotel Payment Method", p.payment_method, "payment_type"),
				"transactions": cint(p.transactions),
				"amount": calc.money(p.amount),
			}
			for p in payments
		],
	}

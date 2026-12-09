"""Endpoints for guests (no login): search and book rooms, then view, cancel or check in online.

Every endpoint is rate limited per IP address. A booking is only ever found by its secret manage token (sent
in the confirmation email), never by its name, and only guest-safe fields are returned.
"""

import re

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit
from frappe.utils import (
	add_days,
	cint,
	flt,
	formatdate,
	getdate,
	now_datetime,
	nowdate,
	strip_html_tags,
	validate_email_address,
)

from hotel_suite.utils import availability, rates
from hotel_suite.utils import calculations as calc
from hotel_suite.utils.emails import manage_url, send_booking_confirmation, send_cancellation
from hotel_suite.utils.guests import find_or_create_guest
from hotel_suite.utils.notify import notify, users_with_role
from hotel_suite.utils.settings import business_date, get_settings, property_times

ID_TYPES = ("Passport", "National ID", "Driving Licence", "Residence Permit", "Other")
MAX_GUESTS = 10


def _settings():
	settings = get_settings()
	if not cint(settings.allow_online_booking):
		frappe.throw(_("Online booking is not available right now. Please contact the hotel."))
	return settings


def _property(name: str) -> str:
	if not name or not frappe.db.get_value(
		"Hotel Property", {"name": name, "is_active": 1, "accepts_online_bookings": 1}
	):
		frappe.throw(_("This hotel cannot be booked online."))
	return name


def _stay(property_name: str, arrival, departure, adults, children, settings) -> tuple:
	try:
		arrival, departure = getdate(arrival), getdate(departure)
	except Exception:
		frappe.throw(_("Choose your dates."))
	today = getdate(nowdate())
	if arrival < today:
		frappe.throw(_("Choose an arrival date from today."))
	if (
		arrival == today
		and settings.same_day_until
		and now_datetime().time() > calc.to_time(settings.same_day_until)
	):
		frappe.throw(_("Bookings for tonight are closed. Please call the hotel."))
	if departure <= arrival:
		frappe.throw(_("The departure must be after the arrival."))
	if (departure - arrival).days > (cint(settings.max_online_nights) or 21):
		frappe.throw(
			_("For stays of more than {0} nights, please contact the hotel.").format(
				cint(settings.max_online_nights) or 21
			)
		)
	if arrival > getdate(
		add_days(max(today, business_date(property_name)), cint(settings.online_days_ahead) or 365)
	):
		frappe.throw(_("These dates cannot be booked yet."))
	adults, children = cint(adults), cint(children)
	if adults < 1 or children < 0 or adults + children > MAX_GUESTS:
		frappe.throw(_("Check the number of guests."))
	return arrival, departure, adults, children


def _online_plans() -> list:
	return frappe.get_all(
		"Rate Plan",
		filters={"is_active": 1, "show_online": 1, "corporate_only": 0},
		fields=["name", "meal_plan", "description", "cancellation_policy"],
		order_by="creation asc",
	)


def _offer(plan, room_type: str, arrival, departure, adults: int, children: int) -> dict | None:
	quoted = rates.quote(plan.name, room_type, arrival, departure, adults, children)
	if rates.plan_problems(plan.name, arrival, departure, quoted, booked_on=nowdate(), online=True):
		return None
	policy = rates.policy_dict(plan.cancellation_policy)
	return {
		"rate_plan": plan.name,
		"meal_plan": plan.meal_plan,
		"total": quoted["total"],
		"average": calc.money(quoted["total"] / quoted["count"]) if quoted["count"] else 0,
		"nights": quoted["count"],
		"policy": rates.policy_summary(policy),
		"refundable": not policy.get("non_refundable"),
		"deposit": calc.deposit_terms(policy, [n["rate"] for n in quoted["nights"]], nowdate(), arrival)[
			"amount"
		],
		"description": strip_html_tags(plan.description or "")[:300],
	}


@frappe.whitelist(allow_guest=True)
@rate_limit(limit=60, seconds=60 * 60)
def search_rooms(property: str, arrival: str, departure: str, adults: int = 2, children: int = 0):
	settings = _settings()
	property_name = _property(property)
	arrival, departure, adults, children = _stay(
		property_name, arrival, departure, adults, children, settings
	)
	free = availability.availability(property_name, arrival, departure)
	plans = _online_plans()
	results = []
	for room_type in frappe.get_all(
		"Room Type",
		filters={"is_active": 1, "show_online": 1},
		fields=[
			"name",
			"description",
			"image",
			"max_adults",
			"max_children",
			"max_occupancy",
			"bed_type",
			"size_sqm",
		],
		order_by="sort_order asc, name asc",
	):
		data = free.get(room_type.name)
		left = min(data["free"].values() or [0]) if data else 0
		if left < 1:
			continue
		if (
			adults > cint(room_type.max_adults)
			or children > cint(room_type.max_children)
			or adults + children > cint(room_type.max_occupancy)
		):
			continue
		offers = [
			o for o in (_offer(p, room_type.name, arrival, departure, adults, children) for p in plans) if o
		]
		if not offers:
			continue
		results.append(
			{
				"room_type": room_type.name,
				"bed_type": room_type.bed_type,
				"size_sqm": flt(room_type.size_sqm),
				"max_occupancy": cint(room_type.max_occupancy),
				"image": room_type.image,
				"description": strip_html_tags(room_type.description or "")[:500],
				"amenities": frappe.get_all(
					"Room Type Amenity",
					filters={"parent": room_type.name, "parenttype": "Room Type"},
					pluck="amenity",
					order_by="idx asc",
				),
				"left": left if left <= 3 else None,
				"offers": sorted(offers, key=lambda o: o["total"]),
			}
		)
	city_tax = ""
	if flt(settings.city_tax_amount) and settings.city_tax_charge_code:
		city_tax = _("City tax of {0} ({1}) is charged at the hotel.").format(
			frappe.format_value(flt(settings.city_tax_amount), {"fieldtype": "Currency"}),
			_(settings.city_tax_basis or "").lower(),
		)
	return {
		"nights": (departure - arrival).days,
		"arrival": formatdate(arrival),
		"departure": formatdate(departure),
		"rooms": results,
		"city_tax": city_tax,
	}


def _clean(value, length: int) -> str:
	return re.sub(r"\s+", " ", str(value or "")).strip()[:length]


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=10, seconds=60 * 60)
def book_room(
	property: str,
	room_type: str,
	rate_plan: str,
	arrival: str,
	departure: str,
	adults: int,
	children: int,
	first_name: str,
	last_name: str,
	email: str,
	phone: str,
	country: str | None = None,
	eta: str | None = None,
	special_requests: str | None = None,
	quoted_total=None,
):
	settings = _settings()
	property_name = _property(property)
	arrival, departure, adults, children = _stay(
		property_name, arrival, departure, adults, children, settings
	)
	first_name, last_name, phone = _clean(first_name, 60), _clean(last_name, 60), _clean(phone, 30)
	email = _clean(email, 120).lower()
	if not first_name or not last_name:
		frappe.throw(_("Enter your first and last name."))
	if not phone:
		frappe.throw(_("Enter a phone number."))
	validate_email_address(email, throw=True)
	if not frappe.db.get_value("Room Type", {"name": room_type, "is_active": 1, "show_online": 1}):
		frappe.throw(_("This room type cannot be booked online."))
	plan = next((p for p in _online_plans() if p.name == rate_plan), None)
	if not plan:
		frappe.throw(_("This rate cannot be booked online."))
	offer = _offer(plan, room_type, arrival, departure, adults, children)
	if not offer:
		frappe.throw(_("This rate is not available for your dates."))
	if quoted_total not in (None, "") and abs(flt(quoted_total) - offer["total"]) > 0.009:
		frappe.throw(
			_("The price has changed since you searched. Please search again."), title=_("Price Changed")
		)
	eta = eta if eta and re.fullmatch(r"\d{2}:\d{2}", eta) else None
	country = country if country and frappe.db.exists("Country", country) else None
	guest = find_or_create_guest(
		f"{first_name} {last_name}", email, phone, nationality=country, country=country
	)
	channel = frappe.db.get_value("Booking Channel", {"channel_type": "Website", "is_active": 1}, "name")
	doc = frappe.new_doc("Room Reservation")
	doc.update(
		{
			"property": property_name,
			"status": "Confirmed" if cint(settings.auto_confirm_online) else "Tentative",
			"booking_channel": channel,
			"guest": guest,
			"guest_name": f"{first_name} {last_name}",
			"email": email,
			"phone": phone,
			"arrival_date": arrival,
			"departure_date": departure,
			"adults": adults,
			"children": children,
			"room_type": room_type,
			"rate_plan": rate_plan,
			"eta": f"{eta}:00" if eta else None,
			"special_requests": _clean(special_requests, 1000) or None,
			"guarantee": "Credit Card",
		}
	)
	doc.flags.online = True
	doc.flags.ignore_permissions = True
	doc.insert()
	if doc.status == "Tentative":
		send_booking_confirmation(doc)
	notify(
		users_with_role("Front Desk Agent", "Hotel Manager"),
		_("New online booking {0}: {1}, {2} to {3}").format(
			doc.name, doc.guest_name, formatdate(doc.arrival_date), formatdate(doc.departure_date)
		),
		doctype="Room Reservation",
		name=doc.name,
	)
	return {
		"reference": doc.name,
		"status": doc.status,
		"manage_url": manage_url(doc),
		"total": doc.estimated_total,
		"deposit": doc.deposit_required,
		"arrival": formatdate(doc.arrival_date),
		"departure": formatdate(doc.departure_date),
		"nights": doc.nights,
	}


# ---------------------------------------------------------------- manage a booking
def booking_by_token(token: str):
	if not token or not re.fullmatch(r"[0-9a-f]{20,64}", str(token)):
		frappe.throw(_("This booking link is not valid."), frappe.DoesNotExistError)
	name = frappe.db.get_value("Room Reservation", {"manage_token": token}, "name")
	if not name:
		frappe.throw(_("This booking link is not valid."), frappe.DoesNotExistError)
	return frappe.get_doc("Room Reservation", name)


def guest_cancellation_fee(doc) -> float:
	if doc.status != "Confirmed":
		return 0.0
	check_in_time, _check_out = property_times(doc.property)
	return calc.cancellation_fee(
		rates.policy_dict(doc.cancellation_policy),
		doc.arrival_date,
		check_in_time,
		now_datetime(),
		[n.rate for n in doc.stay_nights],
	)


def booking_view(doc) -> dict:
	"""What a guest may see of their booking."""
	settings = get_settings()
	hotel = frappe.get_cached_doc("Hotel Property", doc.property)
	upcoming = doc.status in ("Tentative", "Confirmed") and getdate(doc.arrival_date) >= getdate(nowdate())
	return {
		"reference": doc.name,
		"status": doc.status,
		"guest_name": doc.guest_name,
		"arrival": formatdate(doc.arrival_date),
		"departure": formatdate(doc.departure_date),
		"nights": doc.nights,
		"adults": doc.adults,
		"children": doc.children,
		"room_type": doc.room_type,
		"rate_plan": doc.rate_plan,
		"meal_plan": doc.meal_plan,
		"total": doc.estimated_total,
		"deposit": doc.deposit_required,
		"paid": doc.deposit_paid,
		"policy": doc.policy_summary,
		"hotel": {
			"name": hotel.property_name,
			"address": hotel.address,
			"phone": hotel.phone,
			"email": hotel.email,
			"check_in": str(hotel.check_in_time or "")[:5],
			"check_out": str(hotel.check_out_time or "")[:5],
		},
		"can_cancel": bool(upcoming and cint(settings.allow_online_cancellation)),
		"cancellation_fee": guest_cancellation_fee(doc) if upcoming else 0,
		"can_check_in": bool(upcoming and not cint(doc.online_check_in)),
		"checked_in_online": bool(cint(doc.online_check_in)),
	}


@frappe.whitelist(allow_guest=True)
@rate_limit(limit=60, seconds=60 * 60)
def get_booking(token: str):
	return booking_view(booking_by_token(token))


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=5, seconds=60 * 60)
def cancel_booking(token: str, reason: str | None = None):
	from hotel_suite.utils.front_desk import post_fee

	doc = booking_by_token(token)
	view = booking_view(doc)
	if not view["can_cancel"]:
		frappe.throw(_("This booking can no longer be cancelled online. Please contact the hotel."))
	fee = guest_cancellation_fee(doc)
	doc.update(
		{
			"cancelled_on": now_datetime(),
			"cancelled_business_date": business_date(doc.property),
			"cancellation_reason": _clean(reason, 500) or _("Cancelled online by the guest"),
			"cancellation_fee": fee,
		}
	)
	doc.status = "Cancelled"
	doc.flags.status_change = True
	doc.flags.ignore_permissions = True
	doc.save()
	post_fee(doc, fee, _("Cancellation fee ({0})").format(doc.name))
	send_cancellation(doc, fee)
	notify(
		users_with_role("Front Desk Agent", "Hotel Manager"),
		_("Booking {0} ({1}) was cancelled online").format(doc.name, doc.guest_name),
		doctype="Room Reservation",
		name=doc.name,
	)
	return booking_view(doc)


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=10, seconds=60 * 60)
def online_check_in(
	token: str,
	id_type: str,
	id_number: str,
	nationality: str | None = None,
	id_expiry: str | None = None,
	address: str | None = None,
	country: str | None = None,
	eta: str | None = None,
):
	doc = booking_by_token(token)
	if not booking_view(doc)["can_check_in"]:
		frappe.throw(_("Online check-in is not open for this booking."))
	if id_type not in ID_TYPES:
		frappe.throw(_("Choose the type of ID document."))
	id_number = _clean(id_number, 40)
	if not id_number:
		frappe.throw(_("Enter the document number."))
	guest = frappe.get_doc("Hotel Guest", doc.guest)
	guest.id_type, guest.id_number = id_type, id_number
	if id_expiry:
		try:
			guest.id_expiry = getdate(id_expiry)
		except Exception:
			frappe.throw(_("Check the expiry date."))
	for field, value in (("nationality", nationality), ("country", country)):
		if value and frappe.db.exists("Country", value):
			guest.set(field, value)
	if address:
		guest.address = _clean(address, 300)
	guest.flags.ignore_permissions = True
	guest.save()
	doc.db_set("online_check_in", 1)
	if eta and re.fullmatch(r"\d{2}:\d{2}", eta):
		doc.db_set("eta", f"{eta}:00")
	notify(
		users_with_role("Front Desk Agent"),
		_("{0} checked in online for {1}").format(doc.guest_name, formatdate(doc.arrival_date)),
		doctype="Room Reservation",
		name=doc.name,
	)
	return booking_view(doc)

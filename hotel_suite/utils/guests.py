"""Guest profiles: matching, creation and stay history."""

import frappe
from frappe.utils import cint, flt


def split_name(full_name: str) -> tuple[str, str]:
	parts = (full_name or "").strip().split()
	if not parts:
		return "", ""
	return parts[0], " ".join(parts[1:])


def find_guest(email: str | None = None, phone: str | None = None) -> str | None:
	if email:
		name = frappe.db.get_value("Hotel Guest", {"email": email.strip()}, "name", order_by="creation asc")
		if name:
			return name
	if phone:
		return frappe.db.get_value("Hotel Guest", {"phone": phone.strip()}, "name", order_by="creation asc")
	return None


def find_or_create_guest(
	full_name: str,
	email: str | None = None,
	phone: str | None = None,
	company: str | None = None,
	**extra,
) -> str:
	"""The guest with this email (or phone), else a new profile."""
	existing = find_guest(email, phone)
	if existing:
		return existing
	first, last = split_name(full_name)
	guest = frappe.new_doc("Hotel Guest")
	guest.update(
		{
			"first_name": first or full_name,
			"last_name": last,
			"email": (email or "").strip() or None,
			"phone": (phone or "").strip() or None,
			"company": company,
			**{key: value for key, value in extra.items() if value not in (None, "")},
		}
	)
	guest.flags.ignore_permissions = True
	guest.insert()
	return guest.name


def stay_revenue(reservation: str) -> float:
	value = frappe.db.sql(
		"""select sum(t.net_amount) from `tabFolio Transaction` t
		join `tabGuest Folio` f on f.name = t.parent and t.parenttype = 'Guest Folio'
		where f.reservation = %s and t.entry_type = 'Charge' and t.is_void = 0""",
		reservation,
	)
	return flt(value[0][0]) if value and value[0][0] else 0.0


def update_guest_history(guest: str | None):
	"""Stays, nights, revenue and first / last stay on the guest profile (from checked-out stays)."""
	if not guest or not frappe.db.exists("Hotel Guest", guest):
		return
	stays = frappe.get_all(
		"Room Reservation",
		filters={"guest": guest, "status": "Checked Out"},
		fields=["name", "nights", "arrival_date", "departure_date"],
	)
	frappe.db.set_value(
		"Hotel Guest",
		guest,
		{
			"total_stays": len(stays),
			"total_nights": sum(cint(s.nights) for s in stays),
			"total_revenue": sum(stay_revenue(s.name) for s in stays),
			"first_stay": min((s.arrival_date for s in stays), default=None),
			"last_stay": max((s.departure_date for s in stays), default=None),
		},
		update_modified=False,
	)


def update_company_history(company: str | None):
	if not company or not frappe.db.exists("Hotel Company", company):
		return
	stays = frappe.get_all(
		"Room Reservation", filters={"company": company, "status": "Checked Out"}, fields=["name", "nights"]
	)
	frappe.db.set_value(
		"Hotel Company",
		company,
		{
			"total_room_nights": sum(cint(s.nights) for s in stays),
			"total_revenue": sum(stay_revenue(s.name) for s in stays),
		},
		update_modified=False,
	)

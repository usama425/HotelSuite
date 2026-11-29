"""Guest emails: confirmation, cancellation, pre-arrival (online check-in) and the folio at check-out."""

import frappe
from frappe import _
from frappe.utils import get_url

from hotel_suite.utils.notify import send_email


def manage_url(reservation) -> str:
	return get_url(f"/my-booking?token={reservation.manage_token}")


def _args(reservation, **extra) -> dict:
	return {
		"doc": reservation,
		"hotel": frappe.get_cached_doc("Hotel Property", reservation.property),
		"manage_url": manage_url(reservation) if reservation.manage_token else None,
		**extra,
	}


def send_booking_confirmation(reservation) -> bool:
	if not reservation.email or reservation.confirmation_sent:
		return False
	sent = send_email(
		[reservation.email],
		_("Your booking at {0} is confirmed ({1})").format(reservation.property, reservation.name),
		"hotel_booking_confirmation",
		_args(reservation),
		reference=("Room Reservation", reservation.name),
	)
	if sent:
		reservation.db_set("confirmation_sent", 1, update_modified=False)
	return sent


def send_cancellation(reservation, fee: float = 0) -> bool:
	if not reservation.email:
		return False
	return send_email(
		[reservation.email],
		_("Your booking {0} is cancelled").format(reservation.name),
		"hotel_booking_cancelled",
		_args(reservation, fee=fee),
		reference=("Room Reservation", reservation.name),
	)


def send_pre_arrival(reservation) -> bool:
	if not reservation.email or reservation.pre_arrival_sent:
		return False
	sent = send_email(
		[reservation.email],
		_("See you soon at {0}: check in online").format(reservation.property),
		"hotel_pre_arrival",
		_args(reservation),
		reference=("Room Reservation", reservation.name),
	)
	if sent:
		reservation.db_set("pre_arrival_sent", 1, update_modified=False)
	return sent


def send_folios(reservation, folios: list[str]) -> bool:
	"""Thank-you email with each folio attached as a PDF (sent without attachments if PDFs cannot be made)."""
	if not reservation.email or not folios or frappe.flags.in_hotel_demo:
		return False
	attachments = []
	for name in folios:
		try:
			attachments.append(
				frappe.attach_print(
					"Guest Folio", name, file_name=name, print_format="HotelSuite Guest Folio"
				)
			)
		except Exception:
			frappe.log_error(title="HotelSuite: folio PDF failed")
	return send_email(
		[reservation.email],
		_("Thank you for staying at {0}").format(reservation.property),
		"hotel_folio",
		_args(reservation, folios=folios),
		reference=("Room Reservation", reservation.name),
		attachments=attachments or None,
	)

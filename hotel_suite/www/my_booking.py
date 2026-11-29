import re

import frappe
from frappe import _

from hotel_suite.guest_api import ID_TYPES, booking_view

no_cache = 1


def get_context(context):
	context.title = _("Your Booking")
	token = str(frappe.form_dict.get("token") or "")
	context.booking = None
	if re.fullmatch(r"[0-9a-f]{20,64}", token):
		name = frappe.db.get_value("Room Reservation", {"manage_token": token}, "name")
		if name:
			context.booking = booking_view(frappe.get_doc("Room Reservation", name))
			context.token = token
	context.id_types = ID_TYPES
	context.countries = (
		frappe.get_all("Country", pluck="name", order_by="name asc") if context.booking else []
	)
	return context

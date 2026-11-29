import frappe
from frappe import _
from frappe.utils import add_days, cint, nowdate

from hotel_suite.utils.jinja import short_time
from hotel_suite.utils.settings import get_settings

no_cache = 1


def get_context(context):
	settings = get_settings()
	context.title = _("Book a Room")
	context.enabled = cint(settings.allow_online_booking)
	properties = frappe.get_all(
		"Hotel Property",
		filters={"is_active": 1, "accepts_online_bookings": 1},
		fields=[
			"name",
			"property_name",
			"city",
			"address",
			"phone",
			"check_in_time",
			"check_out_time",
			"cover_image",
		],
		order_by="property_name asc",
	)
	for row in properties:
		row["check_in"] = short_time(row.check_in_time)
		row["check_out"] = short_time(row.check_out_time)
	context.properties = properties
	today = nowdate()
	context.min_date = today
	context.default_departure = str(add_days(today, 1))
	context.max_date = str(add_days(today, cint(settings.online_days_ahead) or 365))
	context.terms = settings.booking_terms
	context.countries = frappe.get_all("Country", pluck="name", order_by="name asc")
	return context

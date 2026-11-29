from frappe import _


def get_data():
	return {
		"fieldname": "rate_plan",
		"transactions": [
			{"label": _("Bookings"), "items": ["Room Reservation"]},
			{"label": _("Companies"), "items": ["Hotel Company"]},
		],
	}

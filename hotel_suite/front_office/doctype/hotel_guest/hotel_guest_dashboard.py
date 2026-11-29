from frappe import _


def get_data():
	return {
		"fieldname": "guest",
		"transactions": [
			{"label": _("Stays"), "items": ["Room Reservation"]},
			{"label": _("Billing"), "items": ["Guest Folio"]},
		],
	}

from frappe import _


def get_data():
	return {
		"fieldname": "room",
		"transactions": [
			{"label": _("Stays"), "items": ["Room Reservation", "Guest Folio"]},
			{"label": _("Housekeeping"), "items": ["Housekeeping Task", "Room Block", "Lost and Found Item"]},
		],
	}

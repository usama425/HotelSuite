from frappe import _


def get_data():
	return {
		"fieldname": "property",
		"transactions": [
			{"label": _("Rooms"), "items": ["Guest Room", "Room Block"]},
			{"label": _("Front Office"), "items": ["Room Reservation", "Night Audit"]},
			{"label": _("Housekeeping"), "items": ["Housekeeping Attendant", "Housekeeping Task"]},
		],
	}

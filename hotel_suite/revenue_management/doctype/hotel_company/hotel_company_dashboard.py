from frappe import _


def get_data():
	return {
		"fieldname": "company",
		"transactions": [
			{"label": _("Business"), "items": ["Room Reservation", "Guest Folio"]},
			{"label": _("People"), "items": ["Hotel Guest"]},
		],
	}

from frappe import _


def get_data():
	return {
		"fieldname": "reservation",
		"transactions": [
			{"label": _("Billing"), "items": ["Guest Folio"]},
			{"label": _("Housekeeping"), "items": ["Housekeeping Task", "Lost and Found Item"]},
		],
	}

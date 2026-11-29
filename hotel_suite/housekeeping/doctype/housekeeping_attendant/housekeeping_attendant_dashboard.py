from frappe import _


def get_data():
	return {
		"fieldname": "attendant",
		"transactions": [
			{"label": _("Work"), "items": ["Housekeeping Task"]},
		],
	}

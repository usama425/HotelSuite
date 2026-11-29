// Calendar view: each booking from arrival to departure (all-day, the departure day is exclusive). Dragging a
// booking moves its dates; stretching it changes the departure (see hotel_suite.api.calendar_update).
frappe.views.calendar["Room Reservation"] = {
	field_map: {
		start: "start",
		end: "end",
		id: "name",
		title: "title",
		allDay: "allDay",
		color: "color",
		convertToUserTz: "convertToUserTz",
	},
	get_events_method: "hotel_suite.api.get_calendar_events",
	update_event_method: "hotel_suite.api.calendar_update",
	filters: [
		{ fieldtype: "Link", fieldname: "property", options: "Hotel Property", label: __("Property") },
		{ fieldtype: "Link", fieldname: "room_type", options: "Room Type", label: __("Room Type") },
	],
};

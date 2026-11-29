app_name = "hotel_suite"
app_title = "HotelSuite"
app_publisher = "Usama Abdullah"
app_description = "Hotel property management on Frappe: drag-and-drop room rack, reservations with rate plans and policies, guest folios with split billing, automatic night audit, housekeeping board and an online booking engine (ERPNext optional)"
app_email = "uabdullah425@gmail.com"
app_license = "MIT"
required_apps = ["frappe"]

add_to_apps_screen = [
	{
		"name": "hotel_suite",
		"logo": "/assets/hotel_suite/images/hotelsuite-logo.svg",
		"title": "HotelSuite",
		"route": "/desk/hotelsuite",
		"has_permission": "hotel_suite.utils.permissions.has_app_permission",
	}
]

# Assets
app_include_css = "/assets/hotel_suite/css/hotel_suite.css"
app_include_js = "/assets/hotel_suite/js/hotel_suite.js"
web_include_css = "/assets/hotel_suite/css/hotel_suite_web.css"

# Installation
after_install = "hotel_suite.install.after_install"
after_migrate = "hotel_suite.install.after_migrate"
before_uninstall = "hotel_suite.install.before_uninstall"
before_tests = "hotel_suite.install.before_tests"

# Room attendants only see and update their own housekeeping tasks
permission_query_conditions = {
	"Housekeeping Task": "hotel_suite.utils.permissions.housekeeping_task_query",
}
has_permission = {
	"Housekeeping Task": "hotel_suite.utils.permissions.housekeeping_task_permission",
}

# Optional ERPNext accounting: a cancelled / deleted Journal Entry frees its Night Audit
doc_events = {
	"Journal Entry": {
		"on_cancel": "hotel_suite.utils.accounting.on_journal_entry_cancel",
		"on_trash": "hotel_suite.utils.accounting.on_journal_entry_trash",
	},
}

scheduler_events = {
	"cron": {
		# closes the business day at the audit time set in HotelSuite Settings (when switched on)
		"*/15 * * * *": ["hotel_suite.tasks.run_automatic_night_audits"],
	},
	"hourly": [
		"hotel_suite.tasks.release_expired_holds",
	],
	"daily": [
		"hotel_suite.tasks.send_pre_arrival_emails",
		"hotel_suite.tasks.remind_overdue_deposits",
		"hotel_suite.tasks.refresh_room_service_status",
	],
}

jinja = {
	"methods": [
		"hotel_suite.utils.jinja.get_property",
		"hotel_suite.utils.jinja.folio_lines",
		"hotel_suite.utils.jinja.money_in_words",
		"hotel_suite.utils.jinja.short_time",
	],
}

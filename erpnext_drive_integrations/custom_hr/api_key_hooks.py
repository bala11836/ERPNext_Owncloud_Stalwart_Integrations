"""Who may have an API key (P198): the registrations of api_keys.py. The app's root hooks.py loads this fragment always. Frappe
has signed in who came with a key before any of these hooks runs. It imports nothing."""
K = "erpnext_drive_integrations.custom_hr.api_keys."
doc_events = {"User": {"validate": K + "guard"}}
auth_hooks = [K + "check_request"]

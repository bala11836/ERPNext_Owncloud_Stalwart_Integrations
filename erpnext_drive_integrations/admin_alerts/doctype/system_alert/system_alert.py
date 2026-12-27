from frappe.model.document import Document


class SystemAlert(Document):
    """One alert per source and key, written only by admin_alerts.api and, for a numbered problem, by admin_alerts.problems (no create or write in the UI)."""
    pass

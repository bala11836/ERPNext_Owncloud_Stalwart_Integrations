"""Admin Record State: written by `admin_record/service.py` only; `admin_record/guards.py` refuses everything else."""
from frappe.model.document import Document


class AdminRecordState(Document):
    pass

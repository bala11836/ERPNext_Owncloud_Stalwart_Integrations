"""One session on a thin client, Work or Personal (P236): who, which thin client, which site, the start, the end, the
duration and how it ended. Written only by the server's own calls (thinclient_sessions.api); nobody edits a row. Never
the sites visited, page titles or anything typed."""
from frappe.model.document import Document


class ThinClientSession(Document):
    pass

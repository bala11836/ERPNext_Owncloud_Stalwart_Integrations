"""One LocalSend send or receive on one of our thin clients (P311; owner, 20 December 2026: "LS: server need to keep a
track of who sent whom and what"): the time, from, to, the file's name, size and SHA-256 fingerprint, the result and
where the receiver's copy was saved in Drive. Written only by thinclient_sessions.localsend_api (the thin clients'
reports); nobody edits or deletes a record (only the daily retention job). No copy of the file."""
from frappe.model.document import Document


class LocalSendTransfer(Document):
    pass

"""P217 (S10, the second review's B2): the face queue's photographs leave Frappe's files.

A File is opened by its owner (the supervisor who sent the capture) and by anyone who may read the capture it is
attached to, through Frappe's own `File.has_permission`, which the private file route asks without the apps' hooks;
its address also shows in the attachments, the "Attachment" timeline comment and file lists. This patch moves every
capture's photograph into the store `face_queue.store_photo` writes (a random name in `private/face-queue/`, which no
route serves), sets the capture's `photo` to that name, and deletes the File records and their timeline comments.
Safe to run again: a capture that already holds a store name is skipped.
"""
import frappe

from erpnext_drive_integrations.custom_hr import face_queue

QUEUE = face_queue.QUEUE


def execute():
    moved = 0
    for name, photo in frappe.db.sql(f'SELECT name, photo FROM `tab{QUEUE}`'):
        if face_queue.photo_path(photo):
            continue
        doc = frappe.get_doc(QUEUE, name)
        files = face_queue._photo_names(doc)
        content = None
        for file_name in files:
            try:
                content = frappe.get_doc('File', file_name).get_content()
                break
            except Exception:  # noqa: BLE001 - a record whose file is gone: the next one, or none
                continue
        if isinstance(content, str):
            content = content.encode('latin-1')
        key = face_queue.store_photo(content) if content else None
        for file_name in files:
            file = frappe.get_doc('File', file_name)
            file.flags.field_service = True
            file.delete(ignore_permissions=True)
        frappe.db.set_value(QUEUE, name, 'photo', key, update_modified=False)
        moved += 1 if key else 0
    frappe.db.delete('Comment', {'reference_doctype': QUEUE, 'comment_type': 'Attachment'})
    frappe.db.commit()
    if moved:
        frappe.log_error(title='P217: face queue photographs moved out of Frappe files',
                         message=f'{moved} capture photograph(s) moved to the private face queue store.')

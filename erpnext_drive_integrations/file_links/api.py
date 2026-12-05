"""The link page's signed-in calls, for the Desk and the phone app (P182; `service.py`, `rules.py`).

- `make`: a link for one recipient to a file in Drive the person may read.
- `mine`: my links.
- `revoke`: withdraw one.
- `record`: its download record.
- `mail_links`: links to one file for the recipients of a mail being written (P17).
- `mail_full_copy`: the record of a full copy sent by mail for a legal reason (P17).

The calls for files attached to ERP records (P20) are in `erp_files.py`.

The link page's own open calls (no sign-in) are in `public.py`.
"""
import frappe

from erpnext_drive_integrations.file_links import service


@frappe.whitelist(methods=['POST'])
def make(project=None, path=None, for_whom=None, recipient_email=None, contact=None, days=None, downloads=None,
         needs_code=None, always_latest=None, through=None, request_id=None):
    """Answers {link, state: open, address, valid_until, valid_text, for_whom, recipient_email, file_name, size,
    sha256, downloads_allowed, downloads_used, needs_code, always_latest, ...}. `address` is what the recipient
    opens; `valid_text` is the line that goes under it. Once per request ID; the kept answer never holds the address
    (it is added here, for the maker, while the link is open). `needs_code` is forced on for a sensitive file.
    Refusals: not_available, not_signed_in, not_allowed, rate_limited, no_access, path_invalid, file_not_found,
    file_too_large, drive_unavailable, for_whom_needed, email_invalid, email_needed, contact_not_found,
    days_out_of_range, downloads_out_of_range, request_id_needed, request_id_invalid, request_id_mismatch."""
    from erpnext_drive_integrations.custom_hr import request_log
    service.require_feature()
    service.crash.require_user()
    content = {'project': project, 'path': path, 'for_whom': for_whom, 'recipient_email': recipient_email,
               'contact': contact, 'days': days, 'downloads': downloads, 'needs_code': needs_code,
               'always_latest': always_latest, 'through': through}
    return service.with_address(request_log.once('file_link_make', request_id, lambda: service.make(
        request_id=request_id, **content), content={key: str(value) for key, value in content.items()
                                                    if value is not None}))


@frappe.whitelist(methods=['GET'])
def mine(start=0):
    """Answers {links: [as `make`], more}: the signed-in person's links, newest first, 30 at a time; an open link
    carries its `address`. Refusals: not_available, not_signed_in."""
    return service.mine(start)


@frappe.whitelist(methods=['POST'])
def revoke(link=None, request_id=None):
    """Answers {code: done, link, state: revoked}. Its maker or the admin. Once per request ID. Refusals:
    not_available, not_signed_in, not_found, not_open, request_id_needed, request_id_invalid,
    request_id_mismatch."""
    from erpnext_drive_integrations.custom_hr import request_log
    service.require_feature()
    service.crash.require_user()
    return request_log.once('file_link_revoke', request_id, lambda: service.revoke(link),
                            content={'link': str(link or '')})


@frappe.whitelist(methods=['GET'])
def record(link=None, start=0):
    """Answers {link: as `make` without the address, events: [{kind: Look | Code sent | Wrong code | Download |
    Refused, at, address, user_agent, code: Right | Wrong | Not asked, outcome: ok or a refusal code, sha256,
    size}], more}: the download record, oldest first, 200 at a time. Its maker or the admin. Refusals:
    not_available, not_signed_in, not_found."""
    return service.record(link, start)


@frappe.whitelist(methods=['POST'])
def mail_links(project=None, path=None, attachment=None, to=None, cc=None, bcc=None, days=None, downloads=None,
               needs_code=None, request_id=None):
    """For a mail being written: one Drive file as links for that mail's recipients. The file is named by `project`
    and `path` (a file in one of the person's own site folders of the project's Drive space) or by `attachment` (a
    Drive-kept file of an ERP record the person may read). `to`, `cc` and `bcc` are lists or comma-separated text.
    Answers {links: [{link, address, valid_text, valid_until, file_name, size, needs_code, for: [addresses]}],
    text, html}: `text` and `html` are the lines to put into the mail (each file, its address and the validity
    line). An ordinary file gets one link for all recipients; a sensitive file (or `needs_code`) one link for each
    recipient, and none for a hidden (Bcc) one. Once per request ID; the kept answer never holds an address.
    Refusals: those of `make`, and recipients_needed, too_many_recipients, sensitive_bcc, not_found."""
    from erpnext_drive_integrations.custom_hr import request_log
    from erpnext_drive_integrations.file_links import mail_links as mail
    service.require_feature()
    service.crash.require_user()
    content = {'project': project, 'path': path, 'attachment': attachment, 'to': to, 'cc': cc, 'bcc': bcc,
               'days': days, 'downloads': downloads, 'needs_code': needs_code}
    return mail.shown(request_log.once('file_link_mail', request_id, lambda: mail.for_mail(
        request_id=request_id, **content), content={key: str(value) for key, value in content.items()
                                                    if value is not None}))


@frappe.whitelist(methods=['POST'])
def mail_full_copy(project=None, path=None, attachment=None, to=None, cc=None, bcc=None, reason=None, note=None,
                   request_id=None):
    """Before a full copy of a file is attached to a mail instead of a link: checks that it is allowed (every
    recipient outside the company, a reason from the admin's list, a note) and writes the Full Copy Record.
    Answers {code: recorded, record, file_name, size, sha256, reason}. Once per request ID. Refusals:
    not_available, not_signed_in, no_access, path_invalid, file_not_found, not_found, file_too_large,
    drive_unavailable, email_invalid, recipients_needed, legal_copy_not_set_up, legal_reason_needed,
    legal_note_needed, legal_copy_inside, request_id_needed, request_id_invalid, request_id_mismatch."""
    from erpnext_drive_integrations.custom_hr import request_log
    from erpnext_drive_integrations.file_links import mail_links as mail
    service.require_feature()
    service.crash.require_user()
    content = {'project': project, 'path': path, 'attachment': attachment, 'to': to, 'cc': cc, 'bcc': bcc,
               'reason': reason, 'note': note}
    return request_log.once('file_link_full_copy', request_id, lambda: mail.for_full_copy(
        request_id=request_id, **content), content={key: str(value) for key, value in content.items()
                                                    if value is not None})

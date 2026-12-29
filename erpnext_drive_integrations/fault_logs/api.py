"""The one call of the PCs (docs/guides/fault-logs.md). Written with AI assistance (Claude)."""
import json

import frappe
from frappe.rate_limiter import rate_limit

from erpnext_drive_integrations.fault_logs import rules, service

STATUS = {'not_known': 403, 'off': 404, 'too_many': 429, 'not_available': 503}


def enabled():
    features = frappe.conf.get('cloud_features') or {}
    return features.get('fault_logs', True) is not False and features.get('admin_alerts', True) is not False


def _body():
    request = frappe.request
    if (request.content_length or 0) > rules.BODY_MOST:
        raise rules.Refused('too_big')
    raw = request.get_data()
    if len(raw) > rules.BODY_MOST:
        raise rules.Refused('too_big')
    try:
        body = json.loads(raw)
    except (ValueError, RecursionError):
        raise rules.Refused('bad_request') from None
    if not isinstance(body, dict) or not set(body) <= {'report', 'key', 'signature', 'ticket'}:
        raise rules.Refused('bad_request')
    return body


@frappe.whitelist(allow_guest=True, methods=['POST'])
@rate_limit(limit=120, seconds=60)
def report():
    """A fault report of a PC we know. Answers {ok} or {ok: false, code}, never anything of a report."""
    try:
        if not enabled():
            raise rules.Refused('off')
        body = _body()
        return service.receive(body.get('report'), body.get('key'), body.get('signature'), body.get('ticket'))
    except rules.Refused as error:
        frappe.local.response['http_status_code'] = STATUS.get(error.code, 400)
        return {'ok': False, 'code': error.code}

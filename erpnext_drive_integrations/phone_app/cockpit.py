"""Cockpit cards on the site. The rules are in `cockpit_rules.py`: the figures are ERPNext's own Number Cards, which
the phone reads through ERPNext's own call as the signed-in person; this file only lists which cards a person sees,
and makes the default cards once at migrate."""
import json

import frappe

from erpnext_drive_integrations.phone_app import cockpit_rules as rules

CARD_FIELDS = ['name', 'label', 'type', 'document_type', 'function', 'aggregate_function_based_on',
               'parent_document_type', 'method', 'filters_json', 'dynamic_filters_json', 'currency', 'color',
               'show_percentage_stats']


def rows():
    """The setting's rows as (role, card, sequence): the defaults until the admin ticks "Use my own table" (a
    setting never saved reads as unticked, so a new site has the defaults), then the admin's table."""
    if not frappe.db.exists('DocType', rules.SETTINGS_DOCTYPE):
        return rules.default_rows()
    if not int(frappe.db.get_single_value(rules.SETTINGS_DOCTYPE, 'use_own_cards') or 0):
        return rules.default_rows()
    table = frappe.get_all(rules.ROW_DOCTYPE, filters={'parenttype': rules.SETTINGS_DOCTYPE},
                           fields=['role', 'number_card', 'sequence', 'idx'], order_by='idx asc')
    return [(row.role, row.number_card, row.sequence) for row in table]


def may_read(card, user):
    """ERPNext's own rule for a Number Card (as `number_card.has_permission`): the person may read its document
    type. The figure is then counted under their own permissions by `get_result`."""
    if not card.get('document_type'):
        return False
    return bool(frappe.has_permission(card['document_type'], 'read', user=user))


def cards(user):
    """The person's cards: {cards: [...], skipped: [{name, reason}]}. A card the person may not read is left out
    silently (it is not theirs); a card the phone cannot read is listed under `skipped`, so the admin can see why."""
    names = rules.cards_for(frappe.get_roles(user), rows())
    out, skipped = [], []
    for name in names:
        card = frappe.db.get_value('Number Card', name, CARD_FIELDS, as_dict=True)
        if not card:
            skipped.append({'name': name, 'reason': 'no_card'})
            continue
        if not may_read(card, user):
            continue
        described, reason = rules.describe(card)
        if reason:
            skipped.append({'name': name, 'reason': reason})
        else:
            out.append(described)
    return {'cards': out, 'skipped': skipped}


def ensure_default_cards():
    """At migrate: make each default card whose document type exists and that no card of that name has yet. An
    existing card is never changed, so the admin's edits in ERPNext's Number Card screen stay."""
    if not frappe.db.exists('DocType', 'Number Card'):
        return []
    made = []
    currency = frappe.db.get_default('currency') or ''
    for spec in rules.DEFAULT_CARDS:
        if frappe.db.exists('Number Card', spec['label']) or not frappe.db.exists('DocType', spec['document_type']):
            continue
        doc = frappe.get_doc({
            'doctype': 'Number Card', 'label': spec['label'], 'type': 'Document Type',
            'document_type': spec['document_type'], 'function': spec['function'],
            'aggregate_function_based_on': spec.get('aggregate_function_based_on'),
            'filters_json': json.dumps(spec['filters']), 'dynamic_filters_json': '[]', 'is_public': 1,
            'currency': currency if spec.get('money') else None, 'show_percentage_stats': 0})
        doc.insert(ignore_permissions=True)
        made.append(spec['label'])
    return made

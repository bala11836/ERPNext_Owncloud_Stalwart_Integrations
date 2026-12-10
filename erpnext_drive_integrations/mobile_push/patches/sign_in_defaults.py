"""RT-1, TR-1: write the renewal grace's and the trace keep time's defaults into Native Sign-in Settings. A Single
record gets no values for new fields from the migrate (a missing number reads as 0, which for the grace would mean
"never"); a value the owner already set is kept."""
import frappe

from erpnext_drive_integrations.portal import mobile, trace

SETTINGS = 'Native Sign-in Settings'


def execute():
    for name, value in (('refresh_grace_seconds', mobile.GRACE_DEFAULT), ('trace_keep_days', trace.KEEP_DEFAULT)):
        # Read the stored row itself: get_single_value turns a missing number into 0.
        stored = frappe.db.sql('SELECT value FROM `tabSingles` WHERE doctype=%s AND field=%s', (SETTINGS, name))
        if not stored or stored[0][0] in (None, ''):
            frappe.db.set_single_value(SETTINGS, name, value)

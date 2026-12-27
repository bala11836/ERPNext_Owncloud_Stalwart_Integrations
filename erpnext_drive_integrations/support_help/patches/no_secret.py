"""P198, P347 (owner, 27 December 2026): help viewing counts attempts in place of a one-time secret; the old column and what waited in
the cache go. A question or view that was open ends by itself: its device asks for the attempt."""
import frappe


def execute():
    if frappe.db.has_column('Help Request', 'secret_sha256'):
        frappe.db.sql_ddl('ALTER TABLE `tabHelp Request` DROP COLUMN `secret_sha256`')
    frappe.cache.delete_keys('support-help:secret:')

"""Insights and personal records (owner, 27 December 2026). Read in Insights v3.51.0.

Insights counts every System Manager as its administrator and asks the database past the rights on records. So
(`administrators.InsightsSource`, which every query, chart, preview, native SQL, export and import goes through):

* **Everybody asks only the tables on a list** (`allowed`): record types of the business modules (`personal_rules.OPEN_MODULES`),
  accounts and employees without their personal fields. Every other table, also one that comes with a new version, is the signed-in
  HR Head's, live, as themselves, whoever made the chart.
* **Bank accounts and bookings** (`personal_rules.MONEY`: employees' among them) answer also to who holds a role of accounting.
* **Never in a background job**: an alert or an import runs for nobody present, and its answer goes to others. So no personal
  table comes into Insights' data store, where nothing could tell who may read it.
* **Answers kept for an hour** are kept apart for the HR Head (`own_cache`): the same chart asks again for anybody else, and is
  refused.
* **Copies imported before** and answers kept before are deleted at every migrate (`clear_copies`).

Which reports of the HR Head stop: those that read a personal table from the data store (switch the query to the live
connection), those shown to others, and alerts by mail.
"""
import frappe

from erpnext_drive_integrations.custom_hr import personal_rules as rules

LEFT_BY_AN_IMPORT = 'ibis_duckdb_table_'   # Insights' name for the rows of an import that stopped: the table's own name is lost


def allowed(query):
    """Whether this query may be sent for the person asking."""
    if may_read():
        return True
    if rules.reads_personal(query) or rules.reads_inside(query) or rules.reads_money(query) and not may_read(rules.ACCOUNTS):
        return False
    return only_open(query)


def only_open(query, more=frozenset()):
    """Whether every table a query names is of a record type on the list, or one of `more`."""
    there = getattr(frappe.local, 'personal_tables', None)
    if there is None:
        there = frappe.local.personal_tables = frozenset(frappe.db.get_tables(cached=False))
    known = {each.lower() for each in open_types() | more}
    return all(name in known for name in rules.tables_named(query, there))


def open_types():
    """The record types on the list, by the modules they stand in now."""
    known = getattr(frappe.local, 'personal_open_types', None)
    if known is None:
        rows = frappe.get_all('DocType', filters={'module': ['in', sorted(rules.OPEN_MODULES)]}, pluck='name') or []
        known = frappe.local.personal_open_types = frozenset({*rows, *rules.OPEN_TYPES} - rules.CLOSED_TYPES)
    return known


def may_read(roles=frozenset({rules.HEAD})):
    """Whether the person asking, in a request of their own, holds one of these roles (the HR Head's: personal tables). Insights
    can answer "as the owner of the chart": that owner is not the person asking."""
    if getattr(frappe.local, 'job', None) or not getattr(frappe.local, 'request', None):
        return False
    asking = getattr(frappe.local, 'personal_caller', None) or frappe.session.user
    run_as = getattr(frappe.local, 'insights_permission_user', None) or asking
    return run_as == asking == frappe.session.user and bool(set(roles) & set(frappe.get_roles(asking)))


def remember_caller():
    """auth_hooks: who signed this request, before Insights runs a script as somebody else."""
    frappe.local.personal_caller = frappe.session.user


def own_cache(db):
    """Insights keeps an answer under the query's text and this name of the connection, and gives it to the next who asks."""
    kind = 'personal' if may_read() else 'money' if may_read(rules.ACCOUNTS) else 'others'
    db.db_identity = f"{getattr(db, 'db_identity', '')}|{kind}"


def clear_copies():
    """After every migrate and a restored copy, on the server: personal tables in Insights' data store and the answers it keeps.
    Answers the tables deleted."""
    if 'insights' not in frappe.get_installed_apps():
        return []
    frappe.cache.delete_keys('insights:query_results')
    import insights
    from insights.insights.doctype.insights_data_source_v3 import data_warehouse
    for name, table in frappe.get_all('Insights Table v3', filters={'stored': 1}, fields=['name', 'table'], as_list=True) or []:
        if rules.is_personal_table(table):   # or its daily import would be refused, and reported, every day
            frappe.db.set_value('Insights Table v3', name, 'stored', 0, update_modified=False)
    with insights.warehouse.get_write_connection() as db:
        tables = db.raw_sql('select schema_name, table_name from duckdb_tables() where database_name = current_database()').fetchall()
        found = sorted((schema, table) for schema, table in tables if rules.is_personal_table(table)
                       or table.startswith(LEFT_BY_AN_IMPORT) and rules.has_personal_columns(
                           data_warehouse.get_column_names(db, schema, table)))
        for schema, table in found:
            db.drop_table(table, database=schema, force=True)
    return found

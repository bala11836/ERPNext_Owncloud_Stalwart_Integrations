"""What a site that has lived for years holds, put in past Frappe's checks: rows that point at something that is gone, and rows Frappe refuses
today. An update has to go through all the same, do our steps, and leave the rows of others as they are. Made-up names only."""
SITE, THIRD = 'new.localhost', 'third@example.com'
START = 'import json, frappe\nfrappe.init(site=%r); frappe.connect()\nTHIRD, EMPTIED = %r, %r\n'
# What the update says about them in the error log; anything else there is a failure (trial.nothing_only_logged).
LOGGED = ('Log Settings: rows of record types that are gone were removed', 'Fields made although an older one does not pass: Supplier')
EMPTIED = {'Phone App Settings': 'remind_hours', 'Mail Check Settings': 'stuck_after_minutes'}
START %= (SITE, THIRD, EMPTIED)

PUT = START + '''
def put(doctype, **values):
    frappe.get_doc(dict(values, doctype=doctype)).db_insert()
# two rows of an app that was removed, and somebody's own choice in the same list
for gone in ("Old Message Log", "Old Call Log"):
    put("Logs To Clear", parent="Log Settings", parenttype="Log Settings", parentfield="logs_to_clear", ref_doctype=gone, days=30)
own = {"parent": "Log Settings", "ref_doctype": "Error Log"}
if frappe.db.exists("Logs To Clear", own):
    frappe.db.set_value("Logs To Clear", own, "days", 77)
else:
    put("Logs To Clear", parent="Log Settings", parenttype="Log Settings", parentfield="logs_to_clear", ref_doctype="Error Log", days=77)
# a field that does not pass today, on a form where one of ours has to be put back, and on one whose history we switch on
for form in ("Supplier", "Department"):
    put("Custom Field", name=form + "-custom_old_note", dt=form, fieldname="custom_old_note", label="Old note", fieldtype="HTML", link_filters=json.dumps({"not": "a list"}))
frappe.db.set_value("Custom Field", "Supplier-hov_cin", "label", "Old label")
# a row without any right among the rows the record type itself has (Frappe checks these, not the site's own), and one of our rights taken away
put("DocPerm", parent="Task", parenttype="DocType", parentfield="permissions", role="Sales User", permlevel=0, if_owner=0, read=0, write=0, create=0)
frappe.db.set_value("Custom DocPerm", {"parent": "Task", "role": "Project Coordinator", "permlevel": 0}, "write", 0)
from frappe.core.doctype.doctype.doctype import validate_permissions_for_doctype
try:
    validate_permissions_for_doctype("Task")
    refused = False
except frappe.ValidationError:
    refused = True
# an open assignment of a pay slip that was deleted, and an account that holds the owner's role and a role that is gone
put("ToDo", status="Open", description="Old", reference_type="Salary Slip", reference_name="GONE-1", allocated_to=THIRD, assigned_by="Administrator")
for role in ("Owner Records", "Old App User"):
    put("Has Role", parent=THIRD, parenttype="User", parentfield="roles", role=role)
# boxes of our settings pages stored empty, as a setting that comes with an update is
for page, box in EMPTIED.items():
    frappe.db.delete("Singles", {"doctype": page, "field": box})
    frappe.db.sql("INSERT INTO `tabSingles` (doctype, field, value) VALUES (%s, %s, '')", (page, box))
frappe.db.commit(); frappe.clear_cache()
print("LOOK" + json.dumps([frappe.db.count("Logs To Clear", {"ref_doctype": ["like", "Old %"]}), refused]))
'''

SEEN = START + '''
from erpnext_drive_integrations import settings_fill
pick = lambda doctype, field, **filters: frappe.get_all(doctype, filters=filters, pluck=field)
print("LOOK" + json.dumps({
  "logs": {row.ref_doctype: row.days for row in frappe.get_all("Logs To Clear", filters={"parent": "Log Settings"}, fields=["ref_doctype", "days"])},
  "boxes": {page: [frappe.db.sql("SELECT value FROM `tabSingles` WHERE doctype=%s AND field=%s", (page, box))[0][0], frappe.get_meta(page).get_field(box).default]
            for page, box in EMPTIED.items()},
  "empty": {page: sorted(settings_fill._empty(page)) for page in settings_fill.PAGES if settings_fill._empty(page)},
  "told": pick("Error Log", "error", method="Log Settings: rows of record types that are gone were removed"),
  "undone": pick("Error Log", "method", method=["like", "%not done at this update%"]),
  "old_fields": len(pick("Custom Field", "name", fieldname="custom_old_note")),
  "label": frappe.db.get_value("Custom Field", "Supplier-hov_cin", "label"),
  "tracked": frappe.get_meta("Department").track_changes,
  "rights": len(frappe.get_all("Custom DocPerm", filters={"parent": "Task", "role": ["in", ["Projects Manager", "Project Coordinator"]], "write": 1})),
  "old_right": frappe.db.count("DocPerm", {"parent": "Task", "role": "Sales User", "permlevel": 0, "read": 0}),
  "assigned": pick("ToDo", "status", reference_name="GONE-1"),
  "roles": pick("Has Role", "role", parent=THIRD, parenttype="User"),
}))
'''

AWAY = START + '''
frappe.db.delete("Custom Field", {"fieldname": "custom_old_note"})
frappe.db.delete("DocPerm", {"parent": "Task", "role": "Sales User", "permlevel": 0, "read": 0})
frappe.db.delete("Has Role", {"parent": THIRD, "role": "Old App User"})
frappe.db.delete("ToDo", {"reference_name": "GONE-1"})
frappe.db.commit(); frappe.clear_cache(); print("LOOK1")
'''


def put(check, in_the_site):
    gone, refused = in_the_site(PUT)
    check('the trial itself: two rows of record types that are gone', gone == 2, gone)
    check('the trial itself: Frappe refuses the rights of Task as they are now', refused)


def seen(check, in_the_site):
    now = in_the_site(SEEN)
    logs = now['logs']
    check('the rows of record types that are gone are out of Log Settings', not [each for each in logs if each.startswith('Old')], logs)
    check("somebody's own days stay, and ours are kept long enough", logs.get('Error Log') == 77 and int(logs.get('Activity Log') or 0) >= 180, logs)
    check('one line says which rows went', len(now['told']) == 1 and all(each in now['told'][0] for each in ('Old Message Log', 'Old Call Log')), now['told'])
    check('no step of comfort was left out', now['undone'] == [], now['undone'])
    check('an emptied box holds what applies again', all(value == str(default) for value, default in now['boxes'].values()), now['boxes'])
    check('and no settings page has an empty box', now['empty'] == {}, now['empty'])
    check('our field is put back beside an old one that does not pass, which stays', now['label'] == 'CIN' and now['old_fields'] == 2, (now['label'], now['old_fields']))
    check('the history of departments is on', now['tracked'], now['tracked'])
    check('the right that was taken from a project role is back, and the odd row stays', now['rights'] == 2 and now['old_right'] == 1, (now['rights'], now['old_right']))
    check('the assignment of a pay slip that is gone is closed', now['assigned'] == ['Cancelled'], now['assigned'])
    check("the owner's role is off the account, though it holds a role that is gone", 'Owner Records' not in now['roles'] and 'Old App User' in now['roles'], now['roles'])
    in_the_site(AWAY)

"""P236: when the key of a person's Guest box goes, with the real Frappe: only once a deletion or a leaving is saved for good, and a renamed
account keeps its boxes. The registry and its key are made here, in a folder that goes with the process. Made-up names only."""
SITE = 'new.localhost'

TRIED = '''
import json, tempfile, frappe
from pathlib import Path
frappe.init(site=%r); frappe.connect()
frappe.set_user("Administrator")
from erpnext_drive_integrations.portal import sso
from erpnext_drive_integrations.thinclient_sessions import guest_box
sso.STATE_PATH = str(Path(tempfile.mkdtemp()) / "sessions.sqlite3")
ONE, TWO, THREE, MACHINE, ROOM = "guest.one@example.com", "guest.two@example.com", "guest.three@example.com", "node:x", "1" * 32
KEY = b"k" * 32
company = frappe.get_all("Company", pluck="name")[0]

def person(user):
    frappe.get_doc({"doctype": "User", "email": user, "first_name": "Guest", "send_welcome_email": 0}).insert(ignore_permissions=True)
    staff = frappe.get_doc({"doctype": "Employee", "first_name": "Guest", "company": company, "gender": "Female", "date_of_birth": "1990-01-02",
                            "date_of_joining": "2020-01-02", "status": "Active", "user_id": user})
    staff.flags.ignore_mandatory = True
    return staff.insert(ignore_permissions=True).name

def boxes(user):
    with guest_box._keys() as db:
        return [guest_box._read(row["sealed"], row["box"], user, MACHINE, ROOM) == KEY
                for row in db.execute("SELECT box, sealed FROM guest_boxes WHERE user=?", (user,)).fetchall()]

def refused(fn):
    try:
        fn()
    except Exception as why:
        frappe.db.rollback()
        return type(why).__name__
    return "not refused"

staff = {user: person(user) for user in (ONE, TWO)}
frappe.db.commit()
frappe.conf.cloud_sso_enforced = 1
now = int(guest_box.api.clock())
with guest_box._keys() as db:
    for number, user in enumerate(staff):
        box = str(number) * 32
        db.execute("INSERT INTO guest_boxes (box, site, user, machine, pc, room, sealed, passkeys, made, given, used) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                   (box, guest_box._site(), user, MACHINE, "x", ROOM, guest_box._lock_up(KEY, box, user, MACHINE, ROOM), "[]", now, now, now))
told = {"start": [boxes(ONE), boxes(TWO)]}

told["refused"] = refused(lambda: frappe.delete_doc("User", ONE))
told["after refused"] = boxes(ONE)

def left(then):
    doc = frappe.get_doc("Employee", staff[TWO])
    doc.status, doc.relieving_date = "Left", frappe.utils.today()
    doc.flags.ignore_mandatory = True
    doc.save(ignore_permissions=True)
    then()
def stop():
    raise ValueError
told["left, taken back by"] = refused(lambda: left(stop))
told["after taken back"] = boxes(TWO)
left(frappe.db.commit)
told["after left"] = boxes(TWO)

frappe.rename_doc("User", ONE, THREE, force=True)
frappe.db.commit()
told["renamed"] = [boxes(ONE), boxes(THREE)]
guest_box.purge()
told["and the daily job"] = boxes(THREE)

frappe.delete_doc("Employee", staff[ONE], force=True)
frappe.delete_doc("User", THREE)
told["deleted, not saved yet"] = boxes(THREE)
frappe.db.commit()
told["deleted"] = boxes(THREE)
told["on record"] = guest_box._account_deleted(THREE)
told["by a name that was renamed"] = guest_box._account_deleted(ONE)
frappe.delete_doc("Employee", staff[TWO], force=True)
frappe.delete_doc("User", TWO)
frappe.db.commit()
told["errors"] = frappe.get_all("Error Log", filters={"method": ["like", "P236%%"]}, pluck="method")
print("LOOK" + json.dumps(told))
''' % SITE


def tried(check, in_the_site):
    told = in_the_site(TRIED)
    check('the trial itself: two people, a box each', told['start'] == [[True], [True]], told)
    check('Frappe refuses to delete an account with a staff record', told['refused'] == 'LinkExistsError', told['refused'])
    check('and the box is still there, with its key', told['after refused'] == [True], told)
    check('a leaving that a later step takes back leaves the box', told['left, taken back by'] == 'ValueError' and told['after taken back'] == [True], told)
    check('a leaving that is saved ends it', told['after left'] == [], told)
    check('a renamed account keeps its box, and the key opens it', told['renamed'] == [[], [True]] and told['and the daily job'] == [True], told)
    check('a deleted account keeps it until the deletion is saved', told['deleted, not saved yet'] == [True] and told['deleted'] == [], told)
    check('a deletion is on record, a rename is none', told['on record'] is True and told['by a name that was renamed'] is False, told)
    check('nothing of it is in the error log', told['errors'] == [], told['errors'])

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
FOUR, FIVE, SIX = "guest.four@example.com", "guest.five@example.com", "guest.six@example.com"
ONE, TWO, THREE, MACHINE, ROOM = "guest.one@example.com", "guest.two@example.com", "guest.three@example.com", "node:x", "1" * 32
KEY = b"k" * 32
company = frappe.get_all("Company", pluck="name")[0]

def person(user):
    frappe.get_doc({"doctype": "User", "email": user, "first_name": "Guest", "send_welcome_email": 0}).insert(ignore_permissions=True)
    staff = frappe.get_doc({"doctype": "Employee", "first_name": "Guest", "company": company, "gender": "Female", "date_of_birth": "1990-01-02",
                            "date_of_joining": "2020-01-02", "status": "Active", "user_id": user})
    staff.flags.ignore_mandatory = True
    return staff.insert(ignore_permissions=True).name

def put(number, user, room):
    box, now = number * 32, int(guest_box.api.clock())
    with guest_box._keys() as db:
        db.execute("INSERT INTO guest_boxes (box, site, user, machine, pc, room, sealed, passkeys, made, given, used) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                   (box, guest_box._site(), user, MACHINE, "x", room, guest_box._lock_up(KEY, box, user, MACHINE, room), "[]", now, now, now))

def boxes(user, room=ROOM):
    with guest_box._keys() as db:
        return [guest_box._read(row["sealed"], row["box"], user, MACHINE, room) == KEY
                for row in db.execute("SELECT box, sealed FROM guest_boxes WHERE user=? AND room=?", (user, room)).fetchall()]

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
for number, user in enumerate(staff):
    put(str(number), user, ROOM)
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

# Another account: Frappe refuses to delete a renamed one until its own job has written the new name everywhere.
def account(user):
    frappe.get_doc({"doctype": "User", "email": user, "first_name": "Guest", "send_welcome_email": 0}).insert(ignore_permissions=True)
account(SIX)
frappe.db.commit()
put("7", SIX, ROOM)
frappe.delete_doc("User", SIX)
told["deleted, not saved yet"] = boxes(SIX)
frappe.db.commit()
told["deleted"] = boxes(SIX)
told["on record"] = guest_box._account_deleted(SIX, now)
told["by a name that was renamed"] = guest_box._account_deleted(ONE, now)

# Two accounts made into one: one box can move, one cannot.
for user in (FOUR, FIVE):
    account(user)
frappe.db.commit()
put("4", FOUR, ROOM); put("5", FOUR, "2" * 32); put("6", FIVE, ROOM)
order = []
for name in ("user_deleted", "user_renamed"):
    real = getattr(guest_box, name)
    setattr(guest_box, name, lambda *a, _real=real, _name=name, **k: (order.append(_name), _real(*a, **k))[1])
frappe.rename_doc("User", FOUR, FIVE, force=True, merge=True)
frappe.db.commit()
told["order"] = order
told["merged"] = [boxes(FIVE, "2" * 32), boxes(FIVE)]
guest_box.purge()
told["merged, daily job"] = [boxes(FOUR), boxes(FIVE, "2" * 32), boxes(FIVE)]
for name in staff.values():
    frappe.delete_doc("Employee", name, force=True)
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
    check('two accounts made into one: the box that can move does', told['merged'] == [[True], [True]], told)
    check('and the daily job deletes the other, no more', told['merged, daily job'] == [[], [True], [True]], told)
    print('   Frappe called:', ', '.join(told['order']))
    check('nothing of it is in the error log', told['errors'] == [], told['errors'])

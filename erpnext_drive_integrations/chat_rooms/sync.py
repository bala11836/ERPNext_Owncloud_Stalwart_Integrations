"""Keep the chat rooms in step with the sites (P73): the Frappe side of `rules.py` and `matrix.py`.

Runs after a Field Site or a person's chat name changes (in the background, after the change is saved) and once
an hour for everything, so a missed run heals itself. It does nothing on a site without the private setting
`chat_rooms` = {"url": the chat server inside the private network, "server_name": its name, "token": the bot's
token}. A problem with the chat server never stops a save in the business system; it is logged without any
credential and tried again at the next run.

One person's rooms follow at once (`follow`) when they are let in or taken out of an area, locked, switched off or leave: a job of its own,
kept in the sign-in registry until it is done, so whoever locks somebody never waits for the chat server (`retry`, every five minutes for a day).
"""
import time

import frappe

from erpnext_drive_integrations.chat_rooms import rules
from erpnext_drive_integrations.chat_rooms.matrix import Bot, ChatError

CHAT_NAME_FIELD = 'custom_chat_name'
REMOVED_REASON = 'No longer assigned'
PERSON_JOB = 'erpnext_drive_integrations.chat_rooms.sync.sync_person'
KEEP_TRYING = 86400     # seconds; the hourly run goes on after that
GONE = ('Left', 'Suspended')   # an employee record's states


def settings():
    conf = frappe.conf.get('chat_rooms') or {}
    return conf if conf.get('url') and conf.get('server_name') and conf.get('token') else None


def bot():
    conf = settings()
    return Bot(conf['url'], conf['server_name'], conf['token']) if conf else None


def install():
    """The person's chat name on their User record: set by an administrator until the sign-up service does it
    (P82). It is made once (`firstname.initial`) and not changed afterwards."""
    from erpnext_drive_integrations.migrate_steps import own_fields
    own_fields({'User': [dict(
        fieldname=CHAT_NAME_FIELD, label='Chat name', fieldtype='Data', insert_after='username', unique=1,
        no_copy=1, description='firstname.initial, as held by the sign-in service. Never changed once used.')]})


def validate_user(doc, method=None):
    name = (doc.get(CHAT_NAME_FIELD) or '').strip() or None
    doc.set(CHAT_NAME_FIELD, name)
    if name and not rules.valid_chat_name(name):
        frappe.throw('A chat name is firstname.initial, with an optional number: asha.d, asha.d2')
    before = doc.get_doc_before_save() if hasattr(doc, 'get_doc_before_save') else None
    if before and before.get(CHAT_NAME_FIELD) and before.get(CHAT_NAME_FIELD) != name:
        frappe.throw('A chat name is not changed once it is set: the chat address cannot be renamed.')


def collect():
    """Every site with its member rows, and every enabled person's chat name."""
    people = frappe.get_all('User', filters={'enabled': 1, CHAT_NAME_FIELD: ['is', 'set']},
                            fields=['name', 'full_name', CHAT_NAME_FIELD])
    gone = _gone()
    chat_names = {p['name']: p[CHAT_NAME_FIELD] for p in people if p['name'] not in gone}
    labels = {p['name']: p['full_name'] for p in people}
    from erpnext_drive_integrations.team_tasks import areas
    sites = []
    for site in frappe.get_all('Field Site', fields=['name', 'site_name', 'enabled', 'project']):
        rows = frappe.get_all('Field Site Member', filters={'parent': site['name'], 'parenttype': 'Field Site'},
                              fields=['user', 'team_role', 'enabled', 'verifier', 'department'])
        sites.append({'name': site['name'], 'label': site['site_name'], 'enabled': bool(site['enabled']),
                      'project': site.get('project'),
                      'members': [dict(row, enabled=bool(row['enabled']) and areas.on_site(site, row)) for row in rows], 'labels': labels,
                      'workers': team_workers(site['name'])})
    return sites, chat_names


def _gone():
    """Who left (by the state or by a leaving date that has passed) or is suspended by every employee record of theirs: in no room, though
    the account is still enabled."""
    from erpnext_drive_integrations.custom_hr import access
    states = {}
    for row in frappe.get_all('Employee', filters={'user_id': ['is', 'set']}, fields=['user_id', 'status', 'relieving_date']):
        states.setdefault(row['user_id'], set()).add('Left' if access.leaving_date_passed(row) else row['status'])
    return {user for user, found in states.items() if user and found <= set(GONE)}


def team_workers(site):
    """The approved teams' active workers at this site who have a login (P159): who leads their team and their
    department, for the team and department rooms."""
    from erpnext_drive_integrations.custom_hr import access
    out = []
    for row in frappe.get_all('Field Worker Assignment', filters={'site': site}, fields=['employee', 'supervisor']):
        worker = frappe.db.get_value('Employee', row['employee'], ['user_id', 'department', 'status', 'relieving_date'], as_dict=True)
        if worker and worker.get('status') == 'Active' and worker.get('user_id') and not access.leaving_date_passed(worker):
            out.append({'user': worker['user_id'], 'supervisor': row['supervisor'],
                        'department': worker.get('department')})
    return out


def assignment_changed(doc, method=None):
    """An approved team (a new or changed assignment, or one ended because the worker left): the site's rooms
    follow it (P159)."""
    if settings() and doc.get('site'):
        frappe.enqueue('erpnext_drive_integrations.chat_rooms.sync.sync_site', queue='short', site=doc.site,
                       enqueue_after_commit=True)


def _forget(people, room_id):
    """Who was taken out of a room keeps no tab of it."""
    from erpnext_drive_integrations.chat_rooms import desk_tabs
    for person in people:
        desk_tabs.forget(person, room_id)


def apply(chat, wanted):
    """Make each wanted room real. Returns counts; one room's failure does not stop the others."""
    done = {'created': 0, 'invited': 0, 'removed': 0, 'renamed': 0, 'calls_allowed': 0, 'failed': 0,
            'not_signed_in_yet': 0}
    known, waiting = {}, set()

    def has_account(name):
        """A chat account is made at a person's first sign-in. Until then they are not invited: an invitation
        is accepted automatically only at the moment it is made, so an early one would stay pending."""
        if name not in known:
            known[name] = chat.exists(rules.user_id(name, chat.server))
        if not known[name]:
            waiting.add(name)
        return known[name]

    for alias, room in sorted(wanted.items()):
        try:
            members = [name for name in room['members'] if has_account(name)]
            room_id = chat.room_id(alias)
            if not room_id:
                if members:
                    chat.create_room(alias, room['name'], room['topic'], room['levels'],
                                     [rules.user_id(name, chat.server) for name in members])
                    done['created'] += 1
                    done['invited'] += len(members)
                continue
            states = chat.states(room_id)
            invite, remove = rules.membership_changes(members, sorted(states), chat.user_id)
            # Someone still only invited although their account exists: make the invitation again, so it is accepted.
            again = [person for person, state in sorted(states.items()) if state == 'invite' and person not in remove]
            for person in remove + again:
                chat.remove(room_id, person, REMOVED_REASON)
            _forget(remove, room_id)
            for person in invite + again:
                chat.invite(room_id, person)
            done['invited'] += len(invite) + len(again)
            done['removed'] += len(remove)
            if chat.name(room_id) != room['name']:
                chat.rename(room_id, room['name'])
                done['renamed'] += 1
            if (room['levels'].get('events') or {}).get(rules.CALL_MEMBER) == 0 and chat.allow_calls(room_id, rules.CALL_MEMBER):
                done['calls_allowed'] += 1
        except (ChatError, rules.RuleError) as error:
            done['failed'] += 1
            frappe.log_error(title='Chat room not updated', message='%s: %s' % (alias, error))
    done['not_signed_in_yet'] = len(waiting)
    return done


def apply_spaces(chat, spaces, members=None, left=None, groups=(), site_rooms=None, every_site=()):
    """Make each space and its rooms real, list each room in its space, and, given `members` ({alias: chat names},
    from `rules.space_members`), put people in and take out those no longer wanted. Returns counts; one failure does
    not stop the others. `left` (a dict) is filled with what `_tell_left_alone` needs. `groups`: the rooms no log
    and no alert names, beside the closed ones. `site_rooms`: the rooms of its sites that a space lists (`rules.site_rooms`); `apply` keeps them.
    `every_site`: the addresses of all sites' rooms; one that a space lists but should not (its site moved) is taken off it. Nobody goes in or out by that."""
    done = {'spaces_created': 0, 'rooms_created': 0, 'linked': 0, 'renamed': 0, 'invited': 0, 'removed': 0,
            'calls_allowed': 0, 'closed': 0, 'failed': 0, 'not_signed_in_yet': 0}
    known, waiting, stuck, seen, inside = {}, set(), [], set(), {}

    def has_account(name):
        if name not in known:
            known[name] = chat.exists(rules.user_id(name, chat.server))
        if not known[name]:
            waiting.add(name)
        return known[name]

    def named(room_id, name):
        if chat.name(room_id) != name:
            chat.rename(room_id, name)
            done['renamed'] += 1

    def people(room_id, alias):
        if members is None:
            return
        wanted = [name for name in members.get(alias, []) if has_account(name)]
        states = chat.states(room_id)
        invite, remove = rules.membership_changes(wanted, sorted(states), chat.user_id)
        again = [person for person, state in sorted(states.items()) if state == 'invite' and person not in remove]
        for person in remove + again:
            chat.remove(room_id, person, REMOVED_REASON)
        _forget(remove, room_id)
        for person in invite + again:
            chat.invite(room_id, person)
        done['invited'] += len(invite) + len(again)
        done['removed'] += len(remove)

    def one(alias, step, *what):
        """A site's room is only listed here: a failure (then None) is counted and logged, and never holds up the rooms and people after it."""
        try:
            return step(*what) or True
        except (ChatError, rules.RuleError) as error:
            done['failed'] += 1
            frappe.log_error(title='Chat room not updated', message='%s: %s' % (alias, error))
            if getattr(error, 'status', None) == 403:
                stuck.append(alias)

    listed_in = site_rooms or {}
    at_sites = {alias: one(alias, chat.room_id, alias) for alias in sorted({*every_site, *(a for found in listed_in.values() for a in found)})}
    at_sites = {alias: room_id for alias, room_id in at_sites.items() if isinstance(room_id, str)}      # none before its first member
    seen.update(at_sites.values())
    for space in spaces:
        try:
            space_id = chat.room_id(space['alias'])
            if space_id:
                named(space_id, space['name'])
            else:
                space_id = chat.create_space(space['alias'], space['name'], rules.SPACE_TOPIC, rules.MEMBER_LEVELS)
                done['spaces_created'] += 1
            listed = chat.children(space_id)
            seen.add(space_id)
            inside.update({room_id: space['name'] for room_id in listed})
            people(space_id, space['alias'])
        except (ChatError, rules.RuleError) as error:
            done['failed'] += 1
            frappe.log_error(title='Chat space not updated', message='%s: %s' % (space['alias'], error))
            if getattr(error, 'status', None) == 403:
                stuck.append(space['name'])
            continue
        here = listed_in.get(space['alias'], ())
        for alias, room_id in at_sites.items():
            if alias in here and room_id not in listed:
                done['linked'] += bool(one(alias, chat.add_child, space_id, room_id))
            elif alias not in here and room_id in listed:
                one(alias, chat.remove_child, space_id, room_id)
        for room in space['rooms']:
            unnamed = room['closed'] or room['alias'] in groups
            by_themselves = room['everyone'] and not room['closed']
            try:
                room_id = chat.room_id(room['alias'])
                seen.add(room_id)
                if room_id:
                    # Rooms made before 27 December 2026 let every member of the space in. First, whatever else fails.
                    if not by_themselves and chat.only_invited(room_id):
                        done['closed'] += 1
                    named(room_id, room['name'])
                    # P140: a room made before calls existed lets its members take part in calls.
                    if chat.allow_calls(room_id, rules.CALL_MEMBER):
                        done['calls_allowed'] += 1
                else:
                    room_id = chat.create_child(room['alias'], room['name'], rules.department_topic(space['name']),
                                                rules.MEMBER_LEVELS, space_id, everyone=by_themselves)
                    done['rooms_created'] += 1
                if room['closed']:      # nor does the space say that there is one
                    if room_id in listed:
                        chat.remove_child(space_id, room_id)
                elif room_id not in listed:
                    chat.add_child(space_id, room_id)
                    done['linked'] += 1
                people(room_id, room['alias'])
            except (ChatError, rules.RuleError) as error:
                done['failed'] += 1
                frappe.log_error(title='Chat room not updated', message='%s: %s' % ('a group' if unnamed else room['alias'], error))
                if getattr(error, 'status', None) == 403:
                    stuck.append('a group' if unnamed else '%s: %s' % (space['name'], room['name']))
    if left is not None:
        left.update(seen=seen, inside=inside, stuck=stuck)
    done['not_signed_in_yet'] = len(waiting)
    return done


def _tell_left_alone(chat, spaces, seen, inside, stuck):
    """One alert for the administrators, open as long as it is so: the rooms taken off the server's list, which no run visits, so they keep their
    people, their join rule and their place in the space; and those the bot may not change (`stuck`). It never fails the run."""
    from erpnext_drive_integrations.custom_hr import app_settings
    from erpnext_drive_integrations.team_tasks import areas
    try:
        found = {}
        for alias, name in areas.old_rooms({alias for space in spaces for alias in (space['alias'], *(room['alias'] for room in space['rooms']))}).items():
            room_id = chat.room_id(alias)
            if room_id:
                found[room_id] = '%s: %s' % (inside[room_id], name) if room_id in inside else name
        for room_id, space in inside.items():     # listed there before anybody wrote the rooms down
            if room_id not in seen and room_id not in found:
                found[room_id] = 'a room in %s' % space     # it may be a group: nobody can tell
        names = sorted({*stuck, *found.values()})
        app_settings.alert('chat-rooms-left-alone', 'Chat room not updated', '\n'.join(names)[:2000], state='open' if names else 'resolved')
    except Exception as error:  # noqa: BLE001
        frappe.log_error(title='Chat room not updated', message=type(error).__name__)


def collect_people(chat_names):
    """Each person with a chat name: their level (P121's designation levels, where that module is installed;
    otherwise everyone is a team member), the projects and departments given to them, and their own department."""
    level_of = {}
    try:
        from erpnext_drive_integrations.team_tasks import rules as levels
        if frappe.db.exists('DocType', 'Team Task Level'):
            level_of = {row['designation']: levels.level_of(row['level'])
                        for row in frappe.get_all('Team Task Level', fields=['designation', 'level'])}
        scopes = frappe.get_all('Team Task Scope Item', filters={'parenttype': 'Team Task Scope'},
                                fields=['parent', 'project', 'department']) if level_of else []
    except ImportError:
        scopes = []
    employees = {row['user_id']: row for row in frappe.get_all(
        'Employee', filters={'status': 'Active', 'user_id': ['is', 'set']},
        fields=['name', 'user_id', 'designation', 'department'])}
    from erpnext_drive_integrations.custom_hr import installed
    areas = None
    if level_of:
        from erpnext_drive_integrations.team_tasks import areas
    known = areas.heads() if areas else None
    people = []
    for user, chat_name in sorted(chat_names.items()):
        employee = employees.get(user) or {}
        level, own = level_of.get(employee.get('designation'), rules.MEMBER), employee.get('department')
        mine = [row for row in scopes if row['parent'] == user]
        departments = {row['department'] for row in mine if row.get('department')}
        if level == rules.HEAD and not departments and employee.get('department'):
            departments = {employee['department']}
        if employee:   # who heads a department is installed by the owner (27 December 2026), as in Team Tasks
            level, departments = installed.level(user, level, departments, known, rules.TOP, rules.HEAD, rules.PM, rules.SUPERVISOR)
        projects = {row['project'] for row in mine if row.get('project')}
        if areas and employee:      # what its top person has not confirmed yet does not count
            level, projects, own = areas.standing(user, employee['name'], own, level, projects, bool(departments))
        inside = areas.opened(user, employee.get('name')) if areas and employee else ()
        people.append({'user': user, 'chat_name': chat_name, 'level': level, 'let_in': inside,
                       'projects': projects, 'departments': departments, 'department': own})
    return people


def _ruled():
    """The owner switched on that only an area's top person lets people in (team_tasks/areas.py)."""
    from erpnext_drive_integrations.team_tasks import areas
    return areas.on()


def _departments():
    return [{'name': row['name'], 'label': row.get('department_name')} for row in frappe.get_all('Department', fields=['name', 'department_name'])]


def facts():
    """What every space and room belongs to by the records now (`rules.belongs`); {} without a list, or with a wrong one."""
    layout = frappe.conf.get('chat_spaces')
    if not layout:
        return {}
    try:
        spaces = rules.wanted_spaces(layout)
    except rules.RuleError:   # `sync_spaces` says it
        return {}
    sites = [dict(row, label=row.get('site_name')) for row in frappe.get_all('Field Site', fields=['name', 'site_name', 'project'])]
    return rules.belongs(spaces, sites, _departments())


def groups():
    """{room alias: {'name', 'closed'}} of the groups: the rooms where only the HR Head adds people, with those that were one before."""
    from erpnext_drive_integrations.team_tasks import areas
    return {alias: {'name': one['name'], 'closed': one['closed']} for alias, one in rules.as_kept(facts(), areas.kept_rooms()).items() if one['group']}


def sync_spaces():
    """The spaces of the private site setting `chat_spaces`, and who belongs in them (owner, 29 November 2026)."""
    chat = bot()
    layout = frappe.conf.get('chat_spaces')
    if not chat or not layout:
        return None
    try:
        spaces = rules.wanted_spaces(layout)
    except rules.RuleError as error:
        frappe.log_error(title='Chat spaces not updated', message=str(error))
        return {'failed': 1}
    from erpnext_drive_integrations.team_tasks import areas
    if areas.damaged():
        frappe.log_error(title='Chat spaces not updated', message='Who may see what cannot be read. Every room stays as it is.')
        return {'failed': 1}
    areas.keep_rooms()
    sites, chat_names = collect()
    kept = areas.kept_rooms()
    members = rules.space_members(spaces, collect_people(chat_names), sites, _departments(), _ruled(), kept)
    left = {}
    done = apply_spaces(chat, spaces, members, left, areas.unnamed_rooms(), rules.site_rooms(spaces, sites, kept),
                        [rules.site_alias(site['name']) for site in sites])
    _tell_left_alone(chat, spaces, **left)
    return done


def projects_of(user):
    """The addresses of the spaces this person has as projects, by the records now (`rules.projects_of`); None: not known."""
    from erpnext_drive_integrations.team_tasks import areas
    layout = frappe.conf.get('chat_spaces')
    if not settings() or not layout or areas.damaged():
        return None
    sites, chat_names = collect()
    if user not in chat_names:
        return None
    people = collect_people({user: chat_names[user]})
    return rules.projects_of(rules.wanted_spaces(layout), people[0], sites, _departments(), _ruled(), areas.kept_rooms())


# ---------- one person, at once ----------

def _waiting(query, *values):
    from erpnext_drive_integrations.portal import sso
    with sso.registry() as db:
        db.execute('CREATE TABLE IF NOT EXISTS chat_follow (site TEXT NOT NULL, user TEXT NOT NULL, at INTEGER NOT NULL, PRIMARY KEY(site, user))')
        return [dict(row) for row in db.execute(query, values).fetchall()]


def follow(user):
    """This person's rooms follow now. It never waits for the chat server and never fails for whoever calls it."""
    try:
        if not user or not settings():
            return
        _waiting('INSERT OR REPLACE INTO chat_follow (site, user, at) VALUES (?, ?, ?)', frappe.local.site, user, int(time.time()))
        frappe.enqueue(PERSON_JOB, queue='short', user=user, enqueue_after_commit=True)
    except Exception:  # noqa: BLE001
        frappe.log_error(title='The chat rooms of a person do not follow at once: the hourly run does it')


def sync_person(user):
    """Background job: put one person into the rooms they belong in, and out of all others. What failed is tried again by `retry`."""
    began, chat = int(time.time()), bot()
    if not chat:
        return None
    done = {'invited': 0, 'removed': 0, 'failed': 0}
    try:
        for alias, wanted, name in _rooms_of(user):
            _one_room(chat, alias, wanted, name, done)
    except (ChatError, rules.RuleError) as error:
        done['failed'] += 1
        frappe.log_error(title='Chat rooms of a person not updated', message=str(error))
    if not done['failed']:     # one asked for since this run began stays
        _waiting('DELETE FROM chat_follow WHERE site=? AND user=? AND at<=?', frappe.local.site, user, began)
    return done


def _rooms_of(user):
    """[(alias, whether the person belongs in it, their chat name)]: the spaces before their rooms."""
    name = frappe.db.get_value('User', user, CHAT_NAME_FIELD)
    if not rules.valid_chat_name(name):
        return []
    sites, chat_names = collect()
    here = user in chat_names
    from erpnext_drive_integrations.team_tasks import areas
    if here and areas.damaged():
        raise ChatError('Who may see what cannot be read. The rooms of this person stay as they are.')
    members = {alias: room['members'] for alias, room in rules.wanted_rooms(sites, dict(chat_names, **{user: name})).items()}
    if frappe.conf.get('chat_spaces'):
        found = rules.space_members(rules.wanted_spaces(frappe.conf.get('chat_spaces')), collect_people(chat_names), sites, _departments(), _ruled(), areas.kept_rooms())
        members.update(sorted(found.items(), key=lambda one: not one[0].startswith('space-')))
    return [(alias, here and name in names, name) for alias, names in members.items()]


def _one_room(chat, alias, wanted, name, done):
    try:
        room_id = chat.room_id(alias)
        if not room_id:
            return      # made by the hourly run
        person = rules.user_id(name, chat.server)
        inside = person in chat.states(room_id)
        if inside and not wanted:
            chat.remove(room_id, person, REMOVED_REASON)
            _forget([person], room_id)
            done['removed'] += 1
        elif wanted and not inside and chat.exists(person):
            chat.invite(room_id, person)
            done['invited'] += 1
    except ChatError as error:
        done['failed'] += 1
        from erpnext_drive_integrations.team_tasks import areas
        frappe.log_error(title='Chat room not updated', message='%s: %s' % ('a group' if alias in areas.unnamed_rooms() else alias, error))


def retry():
    """Every five minutes: whom the chat server did not answer for."""
    if not settings():
        return
    now = int(time.time())
    _waiting('DELETE FROM chat_follow WHERE site=? AND at<?', frappe.local.site, now - KEEP_TRYING)
    for row in _waiting('SELECT user FROM chat_follow WHERE site=? AND at<? ORDER BY at LIMIT 20', frappe.local.site, now - 60):
        if (sync_person(row['user']) or {}).get('failed'):
            return      # the server is still away: the others wait too


def sync_all():
    chat = bot()
    if not chat:
        return None
    from erpnext_drive_integrations.team_tasks import areas
    if areas.damaged():     # `sync_spaces` says it; every room stays as it is
        return {'spaces': sync_spaces()}
    sites, chat_names = collect()
    result = apply(chat, rules.wanted_rooms(sites, chat_names))
    result['without_chat_name'] = len(rules.missing_people(sites, chat_names))
    result['spaces'] = sync_spaces()
    return result


def sync_site(site):
    """Only the rooms of one site, right after it changed."""
    from erpnext_drive_integrations.team_tasks import areas
    chat = bot()
    if not chat or areas.damaged():
        return None
    sites, chat_names = collect()
    mine = [s for s in sites if s['name'] == site]
    if not mine:
        return None
    members = {m['user'] for m in mine[0]['members']} | {w['user'] for w in mine[0].get('workers') or []}
    return apply(chat, rules.wanted_rooms(mine, {u: n for u, n in chat_names.items() if u in members}))


def site_changed(doc, method=None):
    if settings():
        frappe.enqueue('erpnext_drive_integrations.chat_rooms.sync.sync_site', queue='short', site=doc.name,
                       enqueue_after_commit=True)


def employee_changed(doc, method=None):
    """Employee on_update: who leaves, is suspended or moves to another department."""
    if any(doc.has_value_changed(field) for field in ('status', 'relieving_date', 'department', 'user_id')):
        before = doc.get_doc_before_save()
        for user in {doc.get('user_id'), before.get('user_id') if before else None} - {None, ''}:
            follow(user)


def incident_changed(doc, method=None):
    """Presence Incident on_update: a key was suspended, or the suspension lifted."""
    if doc.has_value_changed('state'):
        follow(doc.get('user'))


def user_changed(doc, method=None):
    if doc.has_value_changed('enabled'):
        follow(doc.name)
        if not doc.get('enabled'):
            return      # locked: nothing else here may stop that save
    if settings() and (doc.has_value_changed(CHAT_NAME_FIELD) or doc.has_value_changed('enabled')):
        frappe.enqueue('erpnext_drive_integrations.chat_rooms.sync.sync_all', queue='short',
                       enqueue_after_commit=True)


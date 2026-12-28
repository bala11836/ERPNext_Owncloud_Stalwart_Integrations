"""Which chat rooms should exist and who belongs in them (P73). Pure rules: no Frappe, no network.

The business system's bot keeps three kinds of room in step with the sites (owner, 27 November 2026):

* a **site room** per enabled site, for everyone assigned to that site;
* a **team room** per supervisor at a site, for that supervisor, the engineer assigned to them and the site's
  project managers (approvers); since P159 (owner, 1 December 2026) also per engineer who leads a team, and with the
  team's own workers who have a chat name, so the rooms follow the approved teams by themselves;
* a **department room** per department at each site (P159): the site's supervisors and engineers of that
  department and its workers there. Department names come from the business system's records, never this code;
* (until 29 November 2026 also a read-only **Notices room** per person; the owner moved notices into the Desk's
  Inbox and the phone's Inbox, so no such room is made any more. Rooms made earlier are left as they are; their
  addresses stay in the bot's namespace.)

Nothing about rooms is stored in the business system. A room is found by its fixed address (alias), made from the
site's record name and, for a team, the supervisor's chat name, and the members are read from the chat server every
time. A person takes part only when they have a chat name (`firstname.initial`, held by the sign-in service).

Spaces (owner, 29 November 2026): the company's chat is laid out as a **space** per office or site, a **room** per
department inside it, and conversations as threads inside a room. Incidents are posted in the department's room;
there is no room of their own. Which spaces and rooms exist is the company's own list, held in the private site
setting `chat_spaces`, never in this code. A space's rooms may be joined only by members of that space.
"""
import re

CHAT_NAME = re.compile(r'[a-z][a-z0-9]*\.[a-z][a-z0-9]{0,2}')
COMPANY_TOPIC = 'Company room. Messages here are kept by the company.'
NOTICES_TOPIC = 'Messages from the system that only inform. Nobody can reply here.'
# Members may write; only the room's creator (the bot) may invite, remove, rename or change the rules. In a
# Notices room writing needs more than a member has. The creator is not listed: the room rules give it every right.
# P140 (owner, 1 December 2026): members may also join a call. Taking part is a room entry of its own
# (CALL_MEMBER, Element Call's "I am in this call"), which would otherwise need the rule-changing level.
CALL_MEMBER = 'org.matrix.msc3401.call.member'
MEMBER_LEVELS = {'users_default': 0, 'events_default': 0, 'state_default': 100, 'invite': 100, 'kick': 100,
                 'ban': 100, 'redact': 100, 'events': {CALL_MEMBER: 0}}
READ_ONLY_LEVELS = dict(MEMBER_LEVELS, events_default=50, events={})
SPACE_TOPIC = 'Company space. Its rooms are open only to its members.'


class RuleError(ValueError):
    pass


def slug(text, limit=40):
    """A fixed, address-safe form of a record name: lower-case letters, digits and single hyphens."""
    value = re.sub(r'[^a-z0-9]+', '-', str(text or '').lower()).strip('-')[:limit].strip('-')
    if not value:
        raise RuleError('A room needs a name with at least one letter or digit.')
    return value


def valid_chat_name(name):
    return bool(name) and bool(CHAT_NAME.fullmatch(str(name)))


def user_id(chat_name, server):
    if not valid_chat_name(chat_name):
        raise RuleError('Not a chat name: firstname.initial, with an optional number.')
    return '@%s:%s' % (chat_name, server)


def site_alias(site):
    return 'site-' + slug(site)


def team_alias(site, supervisor_chat_name):
    return 'team-%s-%s' % (slug(site, 30), supervisor_chat_name)


def notices_alias(chat_name):
    return 'notices-' + chat_name


def space_alias(space):
    return 'space-' + slug(space, 30)


def site_department_alias(site, department):
    return 'dept-%s-%s' % (slug(site, 30), slug(department, 30))


def department_alias(space, room):
    return 'room-%s-%s' % (slug(space, 30), slug(room, 40))


def department_topic(space):
    return '%s. Messages here are kept by the company.' % space


def wanted_spaces(layout):
    """The spaces and their rooms that should exist, from the private site setting `chat_spaces`.

    Each space: {"space": "Name", "rooms": [...], "head_office": true|false, "sites": [...], "projects": [...]}.
    A room is a name, or {"name": "Name", "departments": [...], "everyone": true|false} ("everyone": every person
    with a login, from every space, as for notices) and "closed": true|false (pay, one person's record, an
    investigation: only whom the HR Head lets in, whatever department, project or level; stronger than "everyone"). Without "departments" a room is the department of
    the same name; without "sites" a space is the field site of the same name (its record name or its site name),
    and its projects are those sites' projects. Returns [{'alias', 'name', 'head_office', 'sites', 'projects',
    'rooms': [{'alias', 'name', 'departments'}]}] in the order given. A space or room left out of the setting later
    is not deleted; a person decides about it."""
    if not isinstance(layout, list):
        raise RuleError('chat_spaces must be a list of spaces.')

    def names(value, what):
        if value is None:
            return None
        if not isinstance(value, list) or not all(isinstance(v, str) and v.strip() for v in value):
            raise RuleError('%s must be a list of names.' % what)
        return [v.strip() for v in value]

    seen, spaces = set(), []
    for entry in layout:
        entry = entry if isinstance(entry, dict) else {}
        name, rooms = str(entry.get('space') or '').strip(), entry.get('rooms')
        if not name or not isinstance(rooms, list):
            raise RuleError('Each space in chat_spaces needs a name and a list of rooms.')
        alias = space_alias(name)
        if alias in seen:
            raise RuleError('Two spaces in chat_spaces have the same name: %s' % name)
        seen.add(alias)
        children = []
        for room in rooms:
            room = room if isinstance(room, dict) else {'name': room}
            label = str(room.get('name') or '').strip()
            child = department_alias(name, label)
            if child in seen:
                raise RuleError('A room is named twice in the space %s: %s' % (name, label))
            seen.add(child)
            children.append({'alias': child, 'name': label, 'everyone': room.get('everyone') is True,
                             'closed': room.get('closed') is True,
                             'departments': names(room.get('departments'), 'A room\'s departments')})
        spaces.append({'alias': alias, 'name': name, 'head_office': entry.get('head_office') is True,
                       'sites': names(entry.get('sites'), 'A space\'s sites'),
                       'projects': names(entry.get('projects'), 'A space\'s projects'), 'rooms': children})
    return spaces


# The levels of the escalation matrix (P121: each designation is mapped to one), as the team tasks module names them.
TOP, HEAD, PM, SUPERVISOR, MEMBER, NO_LOGIN = 'top', 'head', 'pm', 'supervisor', 'member', 'none'
MANAGERS = (TOP, HEAD, PM)


def _key(text):
    return str(text or '').strip().lower()


def _department_label(name):
    """ERPNext adds the company's abbreviation to a department's record name ("Stores - XY")."""
    return re.sub(r'\s+-\s+[^-]+$', '', str(name or '')).strip()


def belongs(spaces, sites, departments):
    """What each space and room belongs to, as {alias: {'name', 'departments', 'single', 'projects', 'sites', 'closed', 'group'}}: the department
    records a room is for, whether it is one department's room, the projects of its space, and a space's sites. A **group** is a room that is closed, or of no project and of
    no single department: only the HR Head adds people there (owner, 27 December 2026; team_tasks/areas.py)."""
    by_key = {}
    for dept in departments:
        for text in (dept['name'], dept.get('label'), _department_label(dept['name'])):
            if text:
                by_key.setdefault(_key(text), set()).add(dept['name'])
    out = {}
    for space in spaces:
        here = _places(space, sites)
        projects = set(space['projects'] or ()) | {s.get('project') for s in here if s.get('project')}
        out[space['alias']] = {'name': space['name'], 'departments': set(), 'single': False, 'projects': set(),
                               'sites': {s['name'] for s in here}, 'closed': False, 'group': False}
        for room in space['rooms']:
            keys = {_key(k) for k in (room['departments'] if room['departments'] is not None else [room['name']])} & set(by_key)
            out[room['alias']] = {'name': room['name'], 'departments': set().union(*[by_key[k] for k in keys]) if keys else set(),
                                  'single': len(keys) == 1, 'projects': set(projects), 'sites': set(), 'closed': room['closed'],
                                  'group': room['closed'] or not projects and len(keys) != 1 and not room['everyone']}
    return out


def as_kept(facts, kept):
    """`belongs` with what the records said when the rooms were last confirmed (team_tasks/areas.py, sealed): a department, project or site that a
    new record of the right name adds to a room opens nothing, and a group stays one, until the HR Head or the owner confirms it."""
    out = {}
    for alias, one in facts.items():
        was = kept.get(alias)
        if was is not None:
            one = dict(one, **{part: one[part] & set(was[part]) for part in ('departments', 'projects', 'sites')})
            one['group'] = one['group'] or was['group']
            one['single'] = one['single'] and not was['group']
        out[alias] = one
    return out


def _places(space, sites):
    wanted = {_key(n) for n in (space['sites'] if space['sites'] is not None else [space['name']])}
    return [s for s in sites if _key(s['name']) in wanted or _key(s.get('label')) in wanted]


def _offices(spaces, sites):
    """The office's own field sites, by record name: of no project, and in no space but a head-office one. Whoever is on such a site alone is in
    the head-office space; being entered on a project's site as well does not take that away (owner, 28 December 2026)."""
    elsewhere = {s['name'] for space in spaces if not space['head_office'] for s in _places(space, sites)}
    return {s['name'] for s in sites if not s.get('project') and s['name'] not in elsewhere}


def site_rooms(spaces, sites, kept=None):
    """{space alias: [addresses of the rooms of its sites]}: the site's own room is listed in the project's space (owner, 28 December 2026).
    Being listed opens nothing. `kept`: as for `space_members`."""
    of = as_kept(belongs(spaces, sites, []), kept or {})
    return {space['alias']: sorted(site_alias(s['name']) for s in _places(space, sites) if s['name'] in of[space['alias']]['sites'])
            for space in spaces}


def projects_of(spaces, person, sites, departments, ruled=True, kept=None):
    """The spaces a person has as projects: neither the head office nor a space they are in only for a room that is for everyone."""
    own = [dict(space, rooms=[room for room in space['rooms'] if not room['everyone'] or room['closed']]) for space in spaces]
    found = space_members(own, [person], sites, departments, ruled, kept)
    return [space['alias'] for space in own if not space['head_office'] and found[space['alias']]]


def _in_room(room, alias, own_department, wide, projects, let_departments, let_groups):
    if room['group'] and alias in let_groups:
        return True
    if room['closed']:
        return False
    return bool(room['projects'] & projects or room['departments'] & wide or own_department in room['departments']
                or room['single'] and room['departments'] & let_departments)


def space_members(spaces, people, sites, departments, ruled=True, kept=None):
    """Who belongs in each space and room (owner, 29 November 2026), as {alias: sorted chat names}.

    * A person's own place: the field sites they are an enabled member of (enabled sites only), and the head-office
      space when they are on no site, or beside their sites when they are a member of the office's own (`_offices`). There they are in the room of their own department (employee record).
    * The level of their designation (P121) widens it; "Top management" opens nothing by itself (owner, 27 December 2026): a department
      head is in the rooms of their departments in every space; a project manager is in every room of the spaces of
      their projects. A person whose designation has no login is in nothing.
    * Whom the head of a department let in (`let_in`: departments, projects, groups; team_tasks/areas.py) is in that department's rooms in
      every space, whom the project manager let in, in every room of the project's spaces, whom the HR Head let in, in that group.
    * A closed room has only those the HR Head let in.
    * `ruled` False (the owner has not switched the rule of areas.py on): as before, top management in every room of every space, and no room is closed.
    * `kept`: what the rooms belonged to when they were last confirmed (`as_kept`).
    * A person is in a space whenever they are in one of its rooms, and in the spaces of their own place.

    `people`: [{'user', 'chat_name', 'level', 'projects', 'departments', 'department'}] (only people with a valid
    chat name are used); `sites`: as for `wanted_rooms`, each with its 'project'; `departments`: [{'name', 'label'}].
    """
    of = as_kept(belongs(spaces, sites, departments), kept or {})
    if not ruled:
        of = {alias: dict(one, closed=False, group=False) for alias, one in of.items()}
    places = {space['alias']: [s for s in _places(space, sites) if s['name'] in of[space['alias']]['sites']] for space in spaces}
    members = {space['alias']: set() for space in spaces}
    members.update({room['alias']: set() for space in spaces for room in space['rooms']})
    head_offices = [space['alias'] for space in spaces if space['head_office']]
    offices = _offices(spaces, sites)
    for p in people:
        name, level = p.get('chat_name'), p.get('level') or MEMBER
        if not valid_chat_name(name) or level == NO_LOGIN:
            continue
        on_sites = {space['alias'] for space in spaces for s in places[space['alias']]
                    if s.get('enabled') and any(m.get('user') == p['user'] and m.get('enabled')
                                                for m in s.get('members') or [])}
        in_office = any(s['name'] in offices and s.get('enabled') and any(m.get('user') == p['user'] and m.get('enabled') for m in s.get('members') or [])
                        for s in sites)
        home = on_sites | set(head_offices) if in_office or not on_sites else on_sites
        let_departments, let_projects, let_groups = (set(one) for one in p.get('let_in') or ((), (), ()))
        wide = set(p.get('departments') or ()) if level in MANAGERS else set()
        projects = (set(p.get('projects') or ()) if level == PM else set()) | let_projects
        for space in spaces:
            own = p.get('department') if space['alias'] in home else None
            for room in space['rooms']:
                if (not ruled and level == TOP or room['everyone'] and not of[room['alias']]['closed']
                        or _in_room(of[room['alias']], room['alias'], own, wide, projects, let_departments, let_groups)):
                    members[room['alias']].add(name)
                    members[space['alias']].add(name)
            if space['alias'] in home:
                members[space['alias']].add(name)
    return {alias: sorted(names) for alias, names in members.items()}


def wanted_rooms(sites, chat_names):
    """The rooms that should exist, as {alias: {'kind', 'name', 'topic', 'levels', 'members'}}.

    `sites` is a list of {'name', 'label', 'enabled', 'labels': {user: full name, for team room titles},
    'members': [{'user', 'team_role', 'enabled', 'verifier', 'department'}], and since P159 'workers': [{'user',
    'supervisor', 'department'}] (the approved teams' workers who have a login)}; `chat_names` maps a user to their
    chat name.
    People without a valid chat name are left out and reported by `missing_people`. A disabled site keeps its
    rooms but with no members, so its people are removed.
    """
    rooms = {}
    for site in sites:
        active = [m for m in site.get('members') or [] if m.get('enabled') and site.get('enabled')]
        named = lambda user: chat_names.get(user) if valid_chat_name(chat_names.get(user)) else None  # noqa: E731
        everyone = sorted({named(m['user']) for m in active} - {None})
        rooms[site_alias(site['name'])] = {
            'kind': 'site', 'name': site.get('label') or site['name'], 'topic': COMPANY_TOPIC,
            'levels': MEMBER_LEVELS, 'members': everyone}
        approvers = {named(m['user']) for m in active if m.get('team_role') == 'Approver'} - {None}
        engineers = {m['user'] for m in active if m.get('team_role') == 'Verifier'}
        workers = site.get('workers') or [] if site.get('enabled') else []
        team_of = {}
        for worker in workers:
            team_of.setdefault(worker.get('supervisor'), set()).add(named(worker.get('user')))
        leads = {}
        for row in site.get('members') or []:
            # A supervisor's row; since P159 also an engineer's who leads a team of their own.
            leads_team = row.get('team_role') == 'Supervisor' or (
                row.get('team_role') == 'Verifier' and row.get('user') in team_of)
            if not leads_team or not named(row['user']):
                continue
            running = bool(row.get('enabled') and site.get('enabled'))
            engineer = named(row.get('verifier')) if row.get('verifier') in engineers else None
            lead = leads.setdefault(row['user'], {'running': False, 'engineers': set()})
            lead['running'] = lead['running'] or running
            if running and engineer:
                lead['engineers'].add(engineer)
        for user, lead in sorted(leads.items()):
            # The engineer named on the supervisor's row counts only while they are an active engineer of the site.
            team = ({named(user)} | lead['engineers'] | approvers | team_of.get(user, set())) if lead['running'] else set()
            label = (site.get('labels') or {}).get(user) or chat_names[user]
            rooms[team_alias(site['name'], named(user))] = {
                'kind': 'team', 'name': '%s: team of %s' % (site.get('label') or site['name'], label),
                'topic': COMPANY_TOPIC, 'levels': MEMBER_LEVELS, 'members': sorted(team - {None})}
        # One room per department at the site (P159): its supervisors and engineers, and its workers there.
        departments = {}
        for row in active:
            if row.get('team_role') in ('Supervisor', 'Verifier') and row.get('department'):
                departments.setdefault(row['department'], set()).add(named(row['user']))
        for worker in workers:
            if worker.get('department'):
                departments.setdefault(worker['department'], set()).add(named(worker.get('user')))
        for department, people in sorted(departments.items()):
            rooms[site_department_alias(site['name'], department)] = {
                'kind': 'department', 'name': '%s: %s' % (site.get('label') or site['name'], department),
                'topic': COMPANY_TOPIC, 'levels': MEMBER_LEVELS, 'members': sorted(people - {None})}
    return rooms


def missing_people(sites, chat_names):
    """Enabled site members who cannot be put into any room because they have no valid chat name."""
    return sorted({m['user'] for site in sites if site.get('enabled') for m in site.get('members') or []
                   if m.get('enabled') and not valid_chat_name(chat_names.get(m['user']))})


def membership_changes(wanted, present, bot):
    """Who to invite and who to remove, given the chat names wanted and the user IDs now joined or invited.

    The bot itself is never removed, and neither is anyone from another server (there is none without
    federation; if one ever appears, a person must look at it)."""
    server = bot.split(':', 1)[1]
    wanted_ids = {user_id(name, server) for name in wanted}
    here = {member for member in present if member != bot}
    return sorted(wanted_ids - here), sorted(m for m in here - wanted_ids if m.endswith(':' + server))

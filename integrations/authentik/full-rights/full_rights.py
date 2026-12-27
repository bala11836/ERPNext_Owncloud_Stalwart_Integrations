"""Nobody holds full rights in the sign-in service (authentik 2026.8.7) in daily work (owner, 27 December 2026; P28).

Run in `ak shell` with a private profile (README.md). It makes one separate account, `full-rights`: the only one with full rights, with no
password, passkey, token or mail address, and **switched off** outside a window. A window is opened by the business system with a signature
(the owner approved it there) or by a command on the server. The administrator then opens the flow `full-rights` in the browser where they
are signed in as themselves, uses their own passkey, and that browser becomes the full-rights account until a **fixed end**:

* the end is an absolute time in the session itself, which authentik compares with the clock at every request. No job, no business system
  and no worker is needed for it, and working on does not move it;
* one sign-in for each approval; a session of the account that did not come through this flow is deleted at its own sign-in event;
* the clean-up deletes the account's sessions and tokens, switches it off, and takes back what would keep the rights: new superusers,
  new groups with full rights, new tokens. It runs when the business system closes the window, on the server's command, and at the first
  event in this service after the end (a notification rule), so also while the business system is down. After the move nobody else may
  hold the rights, so no list of before is asked: everybody else's go.

Whoever has the rights can change these rules within their time: that is noticed (custom_hr/full_rights.py compares them), not prevented.

    plan(profile)  apply(profile, receipt)  check(profile)  rollback(receipt)
    state()                                      # the open window and the last ones
    open_on_server(username, reason, minutes)    # the business system is down, or the owner cannot be reached
    close_on_server()                            # ends it and cleans up
    ready(profile)  move(profile, receipt)  back(receipt)      # moving today's administrators over, and the way back

Written with AI assistance (Claude).
"""
import base64
import json
import os
import re
from pathlib import Path

HEAD = '# Made by integrations/authentik/full-rights/full_rights.py; do not edit here.\n'
ACCOUNT = FLOW = OWN_GROUP = 'full-rights'
APP = 'full-rights-commands'
READER = 'full-rights-reader'
END_RULE = 'full-rights-end'
ALERT_RULE = 'full-rights-alert'
MAIL = 'default-email-transport'      # authentik's own
DENY, PASSKEY, LOGIN = 'full-rights-refused', 'full-rights-passkey', 'full-rights-login'
VIEW = ['authentik_policies_expression.view_expressionpolicy', 'authentik_events.view_event']
LEAST, MOST = 10, 60          # minutes; the owner's setting lies between them
START_MINUTES = 30            # an approval nobody used by then is over

# One text for every policy and for the server's commands, so they all follow the same rules.
CORE = '''
STATE = "unformat_full_rights"      # an attribute of the account; the business system reads it
KEPT = 10                           # the last windows it remembers


def clock():
    from django.utils import timezone
    return timezone.now()


def moment(value):
    from datetime import datetime
    return datetime.fromisoformat(value)


def times(state):
    """The times of a window for its line in the list. Whoever has the rights can write any text there, also a moment no other time zone can
    show, on which whoever reads the line would stop."""
    from datetime import timezone
    out = {}
    for key in ("opened", "used", "until"):
        out[key] = None
        try:
            if 2000 <= moment(state.get(key)).astimezone(timezone.utc).year < 9000:
                out[key] = state.get(key)
        except (AttributeError, OverflowError, TypeError, ValueError):
            pass
    return out


def account(lock=False):
    from authentik.core.models import User
    rows = User.objects.select_for_update() if lock else User.objects
    return rows.filter(uuid=ACCOUNT_ID).first()      # by its number: whoever has the rights can give it another name


def state_of(user):
    value = user.attributes.get(STATE) if isinstance(user.attributes, dict) else None
    return dict(value) if isinstance(value, dict) else {}


def number_of(state):
    """The window's number as the business system names it in its commands: an odd one must not make its end impossible."""
    import hashlib
    import json
    import re
    value = state.get("id")
    if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9._-]{1,64}", value):
        return value
    return "odd-" + hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()[:32]


def fingerprint(value):
    """Made with authentik's own key, so nobody can guess a secret from it."""
    import hashlib
    import hmac
    import json
    from django.conf import settings
    return hmac.new(str(settings.SECRET_KEY).encode(), json.dumps(value, sort_keys=True).encode(), hashlib.sha256).hexdigest()[:16]


def keep(user, state, *fields):
    user.attributes = {**(user.attributes if isinstance(user.attributes, dict) else {}), STATE: state}
    user.save(update_fields=["attributes", *fields])


def running(state):
    return state.get("state") in ("open", "used")


def over(state, at):
    """Whether the window's time is up. What cannot be read is over, and so is a time outside the limits: whoever has the rights can
    write on the account."""
    from datetime import timedelta
    try:
        minutes, start, slack = state["minutes"], moment(state["start_by"]), timedelta(minutes=1)
        if type(minutes) is not int or not LEAST <= minutes <= MOST or start > at + timedelta(minutes=START) + slack:
            return True
        if state["state"] != "used":
            return at >= start
        until = moment(state["until"])
        return at >= until or until > at + timedelta(minutes=minutes) + slack
    except Exception:
        return True


def giving():
    """Every group whose members have full rights."""
    from authentik.core.models import Group
    return Group.objects.filter(is_superuser=True).with_descendants()


def superusers():
    from authentik.core.models import User
    return User.objects.filter(groups__in=giving()).distinct()


def tokens():
    """The tokens somebody could sign in with, also the links of authentik's own admin page. The others are our own ledgers."""
    from django.db.models import Q
    from authentik.core.models import Token, TokenIntents
    return Token.objects.including_expired().filter(
        Q(intent__in=[TokenIntents.INTENT_API, TokenIntents.INTENT_APP_PASSWORD, TokenIntents.INTENT_RECOVERY]) | Q(flowtoken__isnull=False)).select_related("user")


def token_marks():
    """{token: fingerprint}: an old token that was given another key or another end counts as a new one."""
    from authentik.flows.models import FlowToken
    plans = {str(row.pk): [row._plan, str(row.expires)] for row in FlowToken.objects.all()}
    return {str(t.pk): fingerprint([t.user_id, t.intent, t.key, t.expiring, plans.get(str(t.pk))]) for t in tokens()}


def only_way():
    """Whether nobody but the account has full rights: so it is after the move."""
    return not giving().exclude(name=ACCOUNT).exists() and not superusers().exclude(username=ACCOUNT).exists()


def administrators():
    """The people who may ask for a window. After the move their group gives no rights any more."""
    from authentik.core.models import Group, User
    return User.objects.filter(groups__in=Group.objects.filter(name=ADMINS).with_descendants()).distinct()


def role_marks():
    """authentik's own roles: which there are, who holds them, and up to which row they had their permissions."""
    from django.db.models import Max
    from guardian.models import RoleModelPermission, RoleObjectPermission
    from authentik.core.models import GroupRole, UserRole
    from authentik.rbac.models import InitialPermissions, Role
    newest = lambda model: model.objects.aggregate(newest=Max("pk"))["newest"] or 0
    return {"roles": sorted(str(r.pk) for r in Role.objects.all()), "everywhere": newest(RoleModelPermission), "objects": newest(RoleObjectPermission),
            "holders": sorted([f"user {r.user_id} {r.role_id}" for r in UserRole.objects.all()] + [f"group {r.group_id} {r.role_id}" for r in GroupRole.objects.all()]),
            "given": sorted(str(r.pk) for r in InitialPermissions.objects.all())}


def members():
    """[who has which role through a group]. Putting people into groups is ordinary work, so a new one is only named."""
    from authentik.core.models import Group, User
    from authentik.rbac.models import Role
    out = set()
    for role in Role.objects.all():
        for name in User.objects.filter(groups__in=Group.objects.filter(roles=role).with_descendants()).values_list("username", flat=True):
            out.add(f"{role.name}: {name}")
    return sorted(out)


def devices():
    """{passkey or other second step: whose}."""
    from authentik.stages.authenticator import device_classes
    return {f"{model._meta.model_name} {row.pk} {row.user_id}": row.user for model in device_classes() for row in model.objects.select_related("user")}


def setup():
    """{object: name and fingerprint} of what decides who gets in: every policy, mapping, flow, step, provider, group, blueprint and rule."""
    from authentik.blueprints.models import BlueprintInstance
    from authentik.brands.models import Brand
    from authentik.core.models import Application, Group, PropertyMapping, Provider, Source
    from authentik.events.models import NotificationRule, NotificationTransport
    from authentik.flows.models import Flow, FlowStageBinding, Stage
    from authentik.policies.models import Policy, PolicyBinding
    from authentik.rbac.models import InitialPermissions
    from authentik.tenants.models import Tenant
    # What authentik writes itself without anybody changing the object, and lists the steps and bindings show already.
    skip = {"last_updated", "created", "last_applied", "last_applied_hash", "status", "managed_models", "oidc_jwks", "policies", "stages"}
    out = {}
    for model in (Policy, PolicyBinding, PropertyMapping, Flow, FlowStageBinding, Stage, Provider, Application, Source, Brand, BlueprintInstance,
                  NotificationRule, NotificationTransport, InitialPermissions, Group, Tenant):
        rows = model.objects.select_subclasses() if hasattr(model.objects, "select_subclasses") else model.objects.all()
        for row in rows:
            values = {}
            for field in row._meta.concrete_fields:
                if field.name not in skip and not (model is Group and field.name == "attributes"):     # our own notes stand there
                    value = getattr(row, field.attname)
                    values[field.attname] = bytes(value).hex() if isinstance(value, memoryview) else str(value)
            for field in row._meta.many_to_many:
                if field.name not in skip:
                    values[field.name] = sorted(str(pk) for pk in getattr(row, field.name).values_list("pk", flat=True))
            name = str(getattr(row, "name", "") or getattr(row, "slug", "") or getattr(row, "domain", ""))
            if model is FlowStageBinding:
                name = f"{row.target.slug} {row.order}"
            out[f"{row._meta.model_name} {row.pk}"] = f"{fingerprint(values)} {name[:60]}"
    return out


def changed_setup(before):
    """In words, for the owner's list. Nothing of it is undone: it may be the work the window was for."""
    now, out = setup(), []
    for key in sorted({*before, *now}):
        if before.get(key) != now.get(key):
            what = "new" if key not in before else "deleted" if key not in now else "changed"
            out.append(f"{what} {key.split(' ')[0]} {str(now.get(key) or before.get(key)).partition(' ')[2]}".strip())
    return out[:100]


def stop_blueprints(before):
    """A new or changed blueprint is switched off: authentik applies it again every hour, also after the window. Those from files stay."""
    from authentik.blueprints.models import BlueprintInstance
    now, out = setup(), []
    for row in BlueprintInstance.objects.filter(enabled=True):
        key = f"blueprintinstance {row.pk}"
        if before.get(key) != now.get(key) and (row.content or str(row.path).startswith("oci:")):
            BlueprintInstance.objects.filter(pk=row.pk).update(enabled=False)
            out.append(row.name)
    return out


def open_links():
    """[(its number, what it is)]: every link with which somebody can still sign in, or make a passkey, as a person."""
    from django.db.models import Q
    from authentik.core.models import Token, TokenIntents, User
    from authentik.flows.models import FlowToken
    from authentik.stages.invitation.models import Invitation
    alive, admins, out = Q(expiring=False) | Q(expires__gt=clock()), set(administrators().values_list("pk", flat=True)), []
    for invite in Invitation.objects.filter(alive).select_related("flow", "created_by"):
        data = invite.fixed_data if isinstance(invite.fixed_data, dict) else {}
        number = str(data.get("user_id") or "")
        person = User.objects.filter(pk=int(number)).first() if number.isascii() and number.isdigit() and len(number) < 10 else None
        who = person.username if person else str(data.get("email") or "")[:200]
        out.append((f"{invite.pk} {who}", {"kind": invite.flow.slug if invite.flow_id else "any flow", "for": who, "admin": bool(person and person.pk in admins),
                                           "by": invite.created_by.username}))
    recovery = [*Token.objects.filter(alive, intent=TokenIntents.INTENT_RECOVERY).select_related("user"),
                *FlowToken.objects.filter(alive).select_related("user")]
    for token in recovery:
        if str(token.user.uuid) != ACCOUNT_ID:       # its own are deleted at the end
            out.append((str(token.pk), {"kind": "recovery link", "for": token.user.username, "admin": token.user_id in admins, "by": ""}))
    return out


def snapshot():
    """How it is before a window: what is new after it is taken back, or named to the owner."""
    from authentik.core.models import Group
    return {"flagged": sorted(str(g.pk) for g in Group.objects.filter(is_superuser=True)), "giving": sorted(str(g.pk) for g in giving()),
            "people": sorted(u.pk for u in superusers()), "tokens": token_marks(), "admins": sorted(u.pk for u in administrators()),
            "roles": role_marks(), "setup": setup(), "links": sorted(number for number, _ in open_links()),
            "members": members(), "devices": sorted(devices())}


def made_by_account(user, since):
    """The tokens the account made in the window, as the event log has them."""
    from authentik.events.models import Event, EventAction
    found = set()
    for event in Event.objects.filter(action=EventAction.MODEL_CREATED, created__gte=since):
        # Anybody with the rights can also write an event of any form.
        model, by = event.context.get("model") if isinstance(event.context, dict) else None, event.user
        if isinstance(by, dict) and by.get("pk") == user.pk and isinstance(model, dict) and model.get("model_name") == "token":
            found.add(str(model.get("pk")).replace("-", ""))
    return found


def take_rights(user, before):
    """Full rights that came through a group. Without `before` (nobody but the account had them) everybody else's go."""
    from authentik.core.models import Group, GroupParentageNode
    before, found = before or {"flagged": [], "giving": [], "people": []}, {}
    for group in Group.objects.filter(is_superuser=True).exclude(name=ACCOUNT):
        if str(group.pk) not in before["flagged"]:
            group.is_superuser = False
            group.save(update_fields=["is_superuser"])
            found.setdefault("groups", []).append(group.name)
    for group in list(giving().exclude(name=ACCOUNT)):
        if str(group.pk) not in before["giving"]:
            GroupParentageNode.objects.filter(child=group, parent__in=giving()).delete()
            found.setdefault("groups", []).append(group.name)
    for person in list(superusers()):
        if person.pk not in before["people"] and (user is None or person.pk != user.pk):
            person.groups.remove(*[g for g in giving() if g.users.filter(pk=person.pk).exists()])
            found.setdefault("people", []).append(person.username)
    return found


def take_roles(before):
    """New roles, new holders and new permissions of authentik's own roles."""
    from guardian.models import RoleModelPermission, RoleObjectPermission
    from authentik.core.models import GroupRole, Token, UserRole
    from authentik.rbac.models import InitialPermissions, Role
    found, own = [], "ak-managed-role--user-"

    def ordinary(row):
        """Everybody who makes an access key may see it again: authentik notes that as a permission of a role of their own."""
        token = Token.objects.including_expired().filter(pk=row.object_pk).first() if row.permission.codename == "view_token_key" else None
        return token is not None and row.role.name == own + str(token.user_id)

    for model, mark in ((RoleModelPermission, "everywhere"), (RoleObjectPermission, "objects")):
        for row in model.objects.filter(pk__gt=before[mark]).select_related("role", "permission"):
            if model is RoleModelPermission or not ordinary(row):
                found.append(f"{row.role.name}: {row.permission.codename}")
                row.delete()
    for row in InitialPermissions.objects.exclude(pk__in=before["given"]):
        found.append(row.name)
        row.delete()
    for model, kind in ((UserRole, "user"), (GroupRole, "group")):
        for row in model.objects.select_related("role", kind):
            who = getattr(row, kind)
            if f"{kind} {who.pk} {row.role_id}" not in before["holders"] and not (kind == "user" and row.role.name == own + str(who.pk)):
                found.append(f"{row.role.name}: {who.username if kind == 'user' else who.name}")
                row.delete()
    for role in Role.objects.exclude(pk__in=before["roles"]):
        if not (role.name.startswith(own) and UserRole.objects.filter(role=role).exists()):
            found.append(role.name)
            role.delete()
    return found[:100]


def take_tokens(user, before):
    """New tokens, and old ones that were changed. Without a list: those the event log names as made by the account."""
    from datetime import timedelta
    admins = set(administrators().values_list("pk", flat=True))
    # A day back and not the window's own beginning: that stands on the account, and a later one written there would hide them.
    mine = made_by_account(user, clock() - timedelta(days=1)) if user is not None else set()
    now, gone, left = token_marks(), [], []
    for token in list(tokens()):
        key = str(token.pk)
        same = before.get(key) == now.get(key) if before is not None else key.replace("-", "") not in mine
        if same or user is not None and token.user_id == user.pk:
            continue
        # A person may have made an app password of their own in the same half hour: listed, not deleted.
        # After the move `is_superuser` is true for nobody: the administrators' group says who is one.
        if not token.managed and (str(token.pk).replace("-", "") in mine or token.user.type in ("service_account", "internal_service_account")
                                  or token.user.is_superuser or token.user_id in admins):
            gone.append(token.identifier)
            token.delete()
        else:
            left.append(token.identifier)
    return gone, left


def take_back(user, state, whole=False):
    """Undo what would keep the rights after the window. Answers what was found, for the owner. `whole`: the business system knows that
    nobody else had the rights before, so the list on the account, which the rights reach, is not asked for them. Each step stands alone:
    an odd value that somebody wrote stops its own step only, and that is told."""
    from django.db import transaction
    from authentik.core.models import User
    before = state.get("before")
    kinds = {"flagged": list, "giving": list, "people": list, "tokens": dict, "admins": list, "roles": dict, "setup": dict, "links": list, "members": list, "devices": list}
    known = isinstance(before, dict) and all(isinstance(before.get(key), kind) for key, kind in kinds.items())
    whole = whole or state.get("only_way") is True
    found = {} if known else {"snapshot": "missing"}

    def step(name, work):
        try:
            with transaction.atomic():
                return work()
        except Exception:
            found.setdefault("failed", []).append(name)
            return None

    if known or whole:
        found.update(step("rights", lambda: take_rights(user, None if whole else before)) or {})
    elif superusers().exists():
        found["superusers"] = sorted(u.username for u in superusers())
    links = []
    gone, left = step("tokens", lambda: take_tokens(user, before["tokens"] if known else None)) or ([], [])
    if not known:
        found.update({"tokens": gone} if gone else {})
    else:
        mighty = set(administrators().values_list("pk", flat=True))
        named = {"tokens": gone, "tokens_left": left, "roles": step("roles", lambda: take_roles(before["roles"])),
                 "blueprints": step("blueprints", lambda: stop_blueprints(before["setup"])), "setup": step("setup", lambda: changed_setup(before["setup"])),
                 # Making somebody an administrator may be what the window was for: named, not undone. They still need the owner's yes.
                 "administrators": step("administrators", lambda: sorted(User.objects.filter(pk__in=administrators()).exclude(pk__in=before["admins"]).values_list("username", flat=True))),
                 "members": step("members", lambda: [m for m in members() if m not in before["members"]][:100])}
        found.update({key: value for key, value in named.items() if value})
        links = [{"kind": key.partition(" ")[0], "for": who.username, "admin": who.pk in mighty, "by": "", "new": True}
                 for key, who in (step("devices", devices) or {}).items() if key not in before["devices"] and (user is None or who.pk != user.pk)]
    links += [{**what, "new": known and number not in before["links"]} for number, what in step("links", open_links) or []]
    if links:
        found["links"] = links[:100]
    return found


def sessions(user):
    from authentik.core.models import Session
    return Session.objects.filter(authenticatedsession__user=user)


def wipe(user):
    """The account as it is outside a window: no session, no way to sign in, switched off."""
    from authentik.core.models import Token
    from authentik.providers.oauth2.models import AccessToken, AuthorizationCode, DeviceToken, RefreshToken
    from authentik.stages.authenticator import devices_for_user
    found = {"sessions": sessions(user).count(), "own_tokens": 0, "devices": 0}
    sessions(user).delete()
    for token in Token.objects.including_expired().filter(user=user):
        token.delete()
        found["own_tokens"] += 1
    for model in (AccessToken, RefreshToken, AuthorizationCode, DeviceToken):
        model.objects.including_expired().filter(user=user).delete()
    for device in list(devices_for_user(user, confirmed=None)):
        device.delete()
        found["devices"] += 1
    user.usersourceconnection_set.all().delete()
    user.roles.clear()
    if user.has_usable_password():
        user.set_unusable_password()
        found["password"] = 1
    # Also what somebody wrote on the account, such as a mailbox: nothing but our own record stays.
    from uuid import uuid4
    from authentik.core.models import Group, User
    for other in User.objects.filter(username=ACCOUNT).exclude(pk=user.pk):       # somebody else took its name
        other.username, other.is_active = f"{ACCOUNT}-{uuid4().hex}", False
        other.save()
        found["name"] = 1
    user.attributes = {STATE: state_of(user)}
    user.is_active, user.email, user.name, user.username, user.path, user.type = False, "", ACCOUNT, ACCOUNT, ACCOUNT, "internal"
    user.save()
    user.groups.set(Group.objects.filter(name=ACCOUNT))
    return {name: number for name, number in found.items() if number}


def sealed(entry):
    """An entry of the list of ended windows, with a mark only authentik's own key makes."""
    entry = {key: value for key, value in entry.items() if key != "seal"}
    return {**entry, "seal": fingerprint(entry)}


def ended_before(state):
    """The list of ended windows. Whoever has the rights could write there that theirs ended and nothing was found: an entry `finish` did
    not write says so from now on, and the business system tells the owner."""
    out = []
    for entry in state.get("done") if isinstance(state.get("done"), list) else []:
        if isinstance(entry, dict):
            if sealed(entry)["seal"] != entry.get("seal"):
                entry = sealed({**entry, "found": {**(entry["found"] if isinstance(entry.get("found"), dict) else {}), "snapshot": "not written by the end"}})
            out.append(entry)
    return out


def finish(user, state, because, whole=False):
    """The end of a window, for a locked account. First the account is switched off, then the rest."""
    import hashlib
    import json
    # Of the list the clean-up compares with: the business system has the same from the opening, and tells the owner when they differ.
    compared = hashlib.sha256(json.dumps(state.get("before"), sort_keys=True).encode()).hexdigest()
    own = wipe(user)
    found = {**take_back(user, state, whole), **own}
    ended = {**{k: state.get(k) for k in ("id", "person", "name", "minutes", "by", "reason")}, **times(state)}
    ended.update(ended=clock().isoformat(), because=because, found=found, compared=compared)
    seen = state.get("seen") if isinstance(state.get("seen"), dict) else {}
    seen = {**seen, **({str(state.get("by")): ended["ended"]} if state.get("used") else {})}
    closed = {"state": "closed", "last_issued": state.get("last_issued", 0), "seen": seen, "done": [sealed(ended), *ended_before(state)][:KEPT]}
    if len(json.dumps(closed)) > 500_000:        # written by somebody, so that nobody can read the account any more
        found["snapshot"] = "too large"
        closed.update(last_issued=0, seen={by: ended["ended"] for by in ("erp", "server") if state.get("by") == by and state.get("used")}, done=[sealed({"id": number_of(state), "name": "", "ended": ended["ended"], "because": because, "found": found, "compared": compared})])
    keep(user, closed)
    return ended


def after(user, state, whole):
    """The business system's call once the window is over here already: what the first clean-up could not know, for a locked account."""
    late = take_rights(user, None) if whole else {}
    if user is None:
        return late
    done = ended_before(state)
    if late and done:
        done[0] = sealed({**done[0], "found": {**(done[0]["found"] if isinstance(done[0].get("found"), dict) else {}), "late": late}})
    wipe(user)
    if state:
        state["done"] = done
        keep(user, state)
    return late


def own_passkey(person, device=None):
    """Whether this is a passkey of this person from an allowed provider; without a device: whether they have one."""
    from authentik.stages.authenticator_webauthn.models import WebAuthnDevice
    rows = WebAuthnDevice.objects.filter(user=person, confirmed=True)
    rows = rows if device is None else rows.filter(pk=device.pk)
    return any(str(row.aaguid).lower() in PROVIDERS for row in rows)


def open_window(user, person, number, minutes, by, reason=""):
    """For a locked account. An answer is a refusal; None: it is open."""
    from datetime import timedelta
    state, at = state_of(user), clock()
    if running(state):
        if not over(state, at):
            return "open_already"
        finish(user, state, "time")
        state = state_of(user)
    if type(minutes) is not int or not LEAST <= minutes <= MOST:
        return "minutes"
    if person is None or not person.is_active or person.pk == user.pk or person.type not in ("internal", "external") or not own_passkey(person):
        return "person"
    if not administrators().filter(pk=person.pk).exists():
        return "administrator"
    if user.is_active or sessions(user).exists():
        wipe(user)
    state.update(state="open", id=number, person=str(person.uuid), name=person.name or person.username, minutes=minutes, by=by, reason=reason,
                 opened=at.isoformat(), start_by=(at + timedelta(minutes=START)).isoformat(), used=None, until=None, only_way=only_way(), before=snapshot())
    keep(user, state)
    # authentik's own record and, where the alert is set up, its own mail: neither needs the business system.
    from authentik.events.models import Event
    event = Event.new("full_rights_open", app="full-rights", **({"message": ALERT.format(name=state["name"])} if ALERT else {}), by=by, name=state["name"])
    event.set_user(person).save()
    return None
'''

FLOW_CORE = '''
def signed_in(request):
    """The person who is signed in in this browser, read from the table."""
    from authentik.core.models import User
    http = request.http_request
    who = getattr(http, "user", None)
    if who is None or not who.is_authenticated:
        return None
    return User.objects.filter(pk=who.pk, is_active=True).first()


def theirs(user, person):
    """Whether an unused window of this account is open for this person now."""
    state = state_of(user) if user is not None else {}
    return person is not None and state.get("state") == "open" and not over(state, clock()) and state.get("person") == str(person.uuid)


def used_passkey(plan, person):
    devices = (plan.context.get("auth_method_args") or {}).get("mfa_devices") or []
    return any(getattr(device, "user_id", None) == person.pk and own_passkey(person, device) for device in devices)
'''

# Bound negated to a Deny stage: a no, and also an error, refuses.
BEGIN_RULE = FLOW_CORE + '''
plan, person = request.context["flow_plan"], signed_in(request)
if not theirs(account(), person):
    return False
plan.context["pending_user"] = person
return True
'''

PROVED_RULE = FLOW_CORE + '''
plan, person = request.context["flow_plan"], signed_in(request)
return theirs(account(), person) and used_passkey(plan, person)
'''

# On the login stage itself, evaluated right before it runs: a no leaves the stage out, and nobody is signed in.
SWAP_RULE = FLOW_CORE + '''
def become(request):
    from datetime import timedelta
    from django.db import transaction
    plan, person = request.context["flow_plan"], signed_in(request)
    stage = plan.bindings[0].stage
    if stage.name != LOGIN:
        return False
    with transaction.atomic():
        user = account(lock=True)
        if not theirs(user, person) or not used_passkey(plan, person):
            return False
        state, at = state_of(user), clock()
        until = at + timedelta(minutes=state["minutes"])
        state.update(state="used", used=at.isoformat(), until=until.isoformat())
        user.is_active, user.name = True, NAME.format(name=state["name"])
        # Where the invitation page sends a test invitation: the account has no address of its own.
        user.attributes = {**(user.attributes or {}), "settings": {"full_rights": {"mail": person.email}}}
        keep(user, state, "is_active", "name")
    # authentik writes "now + this" into the session as a fixed time (Django: set_expiry with a timedelta).
    stage.session_duration = "minutes=" + str(state["minutes"])
    plan.context["pending_user"] = account()
    return True


return become(request)
'''

COMMAND_RULE = '''
def proven(kind, number, person, minutes, issued, proof):      # SITE: a test copy of the business system holds the same key
    import base64
    import json
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    try:
        text = json.dumps(["unformat-full-rights-2", SITE, kind, number, person, minutes, issued], separators=(",", ":")).encode()
        Ed25519PublicKey.from_public_bytes(base64.b64decode(KEY)).verify(base64.b64decode(proof, validate=True), text)
        return True
    except Exception:
        return False


def command(request, message):
    """The business system's call. Anything else that evaluates the application is refused."""
    from django.db import transaction
    from authentik.core.models import Application, User
    http, obj = request.http_request, request.obj
    if (http is None or request.context.get("flow_plan") is not None or not isinstance(obj, Application) or obj.slug != APP
            or not str(getattr(http, "path", "")).endswith("/core/applications/" + APP + "/check_access/")):
        return False
    # The header is the lock: a link or a page of another site can carry somebody's cookie, never this header.
    scheme, _, token = str(http.META.get("HTTP_AUTHORIZATION", "")).partition(" ")
    caller, query = getattr(http, "user", None), getattr(http, "GET", {})
    if not (scheme.lower() == "bearer" and token.strip() and caller is not None and getattr(caller, "is_authenticated", False) and caller.is_active):
        message("FULL_RIGHTS_REFUSED caller")
        return False
    # An end needs the signature only: else whoever has the rights makes the business system's account an administrator, and nothing ends any more.
    if query.get("kind") not in ("close", "close-all") and not (
            caller.type == "service_account" and not caller.is_superuser and caller.all_groups().filter(name=GROUP).exists()
            and not administrators().filter(pk=caller.pk).exists()):
        message("FULL_RIGHTS_REFUSED caller")
        return False
    kind, number, person, minutes, issued, proof = (str(query.get(key, "")) for key in ("kind", "id", "person", "minutes", "issued", "proof"))
    if kind not in ("open", "close", "close-all") or not 0 < len(number) <= 64 or not all(v.isascii() and v.isdigit() and len(v) < 12 for v in (minutes, issued)):
        message("FULL_RIGHTS_REFUSED request")
        return False
    minutes, issued = int(minutes), int(issued)
    # A repeated "close" only ends the window it names, so a wrong clock never keeps one open; every other old command is refused. "any":
    # the business system reads the number from the account, where whoever has the rights can write another one or give its name away.
    if not proven(kind, number, person, minutes, issued, proof) or (kind != "close" or number == "any") and abs(clock().timestamp() - issued) > FRESH:
        message("FULL_RIGHTS_REFUSED proof")
        return False
    with transaction.atomic():
        user = account(lock=True)
        whole = kind == "close-all" and MOVED
        if user is None:
            after(None, {}, whole)
            message("FULL_RIGHTS_REFUSED account")
            return False
        state = state_of(user)
        if kind != "open":
            # Only the window that is meant. With none open the account is only put back as it should be.
            last = state["done"][0] if isinstance(state.get("done"), list) and state["done"] and isinstance(state["done"][0], dict) else None
            if (kind, number) != ("close", "any") and number != (number_of(state) if running(state) else number_of(last) if kind == "close-all" and last else number):
                message("FULL_RIGHTS_REFUSED other")
                return False
            # "close-all": the business system knows that nobody but the account may have full rights. MOVED says it here: `move` and `back`
            # write it, so a business system that did not hear of the way back takes nothing from today's administrators.
            finish(user, state, "closed", whole) if running(state) else after(user, state, whole)
        else:
            last = state.get("last_issued")
            if issued <= (last if type(last) is int and last < clock().timestamp() + FRESH else 0):
                message("FULL_RIGHTS_REFUSED again")
                return False
            refused = open_window(user, User.objects.filter(uuid=person).first(), number, minutes, "erp")
            if refused:
                message("FULL_RIGHTS_REFUSED " + refused)
                return False
            keep(user, {**state_of(user), "last_issued": issued})
    message("FULL_RIGHTS_OK")
    return True


return command(request, ak_message)
'''

# On a notification rule: authentik evaluates it for every event it writes down, in its own worker.
END_RULE_TEXT = '''
def watch():
    from datetime import timedelta
    from django.db import transaction
    from authentik.core.models import User
    with transaction.atomic():
        user = account(lock=True)
        if user is None:
            return
        state, at = state_of(user), clock()
        if running(state):
            person = User.objects.filter(uuid=state.get("person"), is_active=True).first()
            if over(state, at) or person is None:
                finish(user, state, "time" if person else "person")
            elif state["state"] == "used":
                # Not through our flow (a recovery link, another flow): such a session ends later than the window.
                sessions(user).filter(expires__gt=moment(state["until"]) + timedelta(seconds=30)).delete()
            else:
                sessions(user).delete()
        elif user.is_active or sessions(user).exists():
            wipe(user)


watch()
return False      # nobody is notified by this rule
'''

ALERT_TEXT = '''
event = request.context.get("event")
return event is not None and event.action == "custom_full_rights_open"
'''


def _text(rule, p):
    constants = {'KEY': p['public_key'], 'GROUP': p['caller_group'], 'ACCOUNT': ACCOUNT, 'APP': APP, 'LOGIN': LOGIN, 'NAME': p['texts']['name'],
                 'PROVIDERS': sorted(v.lower() for v in p['passkey_providers']), 'LEAST': LEAST, 'MOST': MOST, 'START': START_MINUTES, 'FRESH': 300,
                 'ADMINS': p['admin_group'], 'SITE': p['site'], 'ACCOUNT_ID': p.get('account_id', ''), 'ALERT': p['texts'].get('alert') or ''}
    return HEAD + ''.join(f'{name} = {value!r}\n' for name, value in constants.items()) + CORE + rule


def expressions(p):
    alert = {ALERT_RULE: HEAD + ALERT_TEXT} if p.get('alert_group') else {}
    return {**alert, 'full-rights-begin': _text(BEGIN_RULE, p), 'full-rights-proved': _text(PROVED_RULE, p), 'full-rights-swap': _text(SWAP_RULE, p),
            APP: _text(f'\nMOVED = {bool(p.get("moved"))!r}\n' + COMMAND_RULE, p), END_RULE: _text(END_RULE_TEXT, p)}


def _known(p):
    """The profile with what the installed policies hold: the account's number, and whether the move was made."""
    from authentik.core.models import User
    from authentik.policies.expression.models import ExpressionPolicy
    text = ExpressionPolicy.objects.filter(name=APP).values_list('expression', flat=True).first() or ''
    said = re.search(r"(?m)^ACCOUNT_ID = '([0-9a-f-]{36})'$", text)
    user = User.objects.filter(uuid=said[1]).first() if said else None
    user = user or User.objects.filter(username=ACCOUNT, path=ACCOUNT).first()
    return {**p, 'account_id': str(user.uuid) if user else '', 'moved': '\nMOVED = True\n' in text}


def checked(profile):
    """The profile, or ValueError naming every problem."""
    problems, p = [], dict(profile)
    if not isinstance(p.get('expect_base_url'), str) or not p['expect_base_url'].startswith('https://'):
        problems.append('expect_base_url: the https address of the sign-in service this profile is for')
    for key, what in (('caller_group', 'the group of the business system\'s service account'), ('staff_group', 'the group everybody who signs in is in'),
                      ('admin_group', 'the group of the administrators, "authentik Admins"'),
                      ('site', 'the name of the business system\'s site, what `full_rights.site` prints')):
        if not isinstance(p.get(key), str) or not p[key].strip():
            problems.append(f'{key}: {what}')
    if not isinstance(p.get('passkey_providers'), list) or not p['passkey_providers'] or not all(isinstance(v, str) and len(v) == 36 for v in p['passkey_providers']):
        problems.append('passkey_providers: the aaguid values of integrations/authentik/passkey-providers.json')
    texts = p.get('texts')
    if not isinstance(texts, dict) or not all(isinstance(texts.get(k), str) and texts[k].strip() for k in ('title', 'refused', 'name')) or '{name}' not in str(texts.get('name')):
        problems.append('texts: title, refused and name (with {name}), as the owner agreed them')
    elif p.get('alert_group') and '{name}' not in str(texts.get('alert')):
        problems.append('texts: alert (with {name}), the mail authentik sends to alert_group when a window opens, as the owner agreed it')
    try:
        if len(base64.b64decode(p['public_key'], validate=True)) != 32:
            raise ValueError
    except (KeyError, TypeError, ValueError):
        problems.append('public_key: what `full_rights.public_key` of the business system prints')
    if problems:
        raise ValueError('; '.join(problems))
    return p


def _here(url):
    return os.environ.get('AUTHENTIK_WEB__BASE_URL', '').rstrip('/') == url.rstrip('/')


def _core(text=None):
    """CORE's functions, as the installed command policy has them."""
    if text is None:
        from authentik.policies.expression.models import ExpressionPolicy
        policy = ExpressionPolicy.objects.filter(name=APP).first()
        if policy is None or not policy.expression.startswith(HEAD):
            raise RuntimeError('apply(profile, receipt) has not run here')
        text = policy.expression
    space = {}
    exec(compile(text.split('\ndef proven(', 1)[0], 'full_rights core', 'exec'), space)
    return space


def _objects(p):
    """What there is to be: [(model, its key, its fields)], in the order in which it is made."""
    from authentik.core.models import Application, Group
    from authentik.events.models import NotificationRule
    from authentik.flows.models import Flow
    from authentik.policies.expression.models import ExpressionPolicy
    from authentik.stages.authenticator_validate.models import AuthenticatorValidateStage
    from authentik.stages.deny.models import DenyStage
    from authentik.stages.user_login.models import UserLoginStage
    rows = [(Group, {'name': OWN_GROUP}, {'is_superuser': True}),
            *[(ExpressionPolicy, {'name': name}, {'expression': text, 'execution_logging': False}) for name, text in expressions(p).items()],
            (DenyStage, {'name': DENY}, {'deny_message': p['texts']['refused']}),
            (AuthenticatorValidateStage, {'name': PASSKEY}, {'device_classes': ['webauthn'], 'not_configured_action': 'deny', 'last_auth_threshold': 'seconds=0',
                                                              'webauthn_user_verification': 'required'}),
            # The policy puts the approved minutes in; should it ever not, the shortest time stands here.
            (UserLoginStage, {'name': LOGIN}, {'session_duration': f'minutes={LEAST}', 'remember_me_offset': 'seconds=0', 'remember_device': 'seconds=0',
                                               'terminate_other_sessions': True}),
            # `stage_configuration`: authentik never takes such a flow's plan from its cache, and never picks it as a default.
            (Flow, {'slug': FLOW}, {'name': 'Full rights', 'title': p['texts']['title'], 'designation': 'stage_configuration',
                                    'authentication': 'require_authenticated', 'denied_action': 'message', 'policy_engine_mode': 'all'}),
            (Application, {'slug': APP}, {'name': 'Full rights: the business system\'s calls', 'provider': None, 'meta_launch_url': '', 'policy_engine_mode': 'all'}),
            (NotificationRule, {'name': END_RULE}, {'destination_group': None, 'destination_event_user': False, 'severity': 'notice'})]
    if p.get('alert_group'):
        rows.append((NotificationRule, {'name': ALERT_RULE}, {'destination_group': Group.objects.filter(name=p['alert_group']).first(),
                                                              'destination_event_user': False, 'severity': 'alert'}))
    return rows


def _steps(flow):
    """[(order, stage name, policy name, negate, failure_result)] of our flow; the browser block may add a step of its own before the login."""
    from authentik.flows.models import FlowStageBinding
    from authentik.policies.models import PolicyBinding
    out = []
    for step in FlowStageBinding.objects.filter(target=flow).order_by('order'):
        rules = [(b.policy.name if b.policy_id else None, b.negate, b.failure_result) for b in PolicyBinding.objects.filter(target=step, enabled=True)]
        out.append((step.order, step.stage.name, rules, step.evaluate_on_plan, step.re_evaluate_policies))
    return out


WANTED = [(10, DENY, [('full-rights-begin', True, True)], False, True), (20, PASSKEY, [], False, True),
          (30, DENY, [('full-rights-proved', True, True)], False, True), (100, LOGIN, [('full-rights-swap', False, False)], False, True)]


def _differs(row, fields):
    return [name for name, value in fields.items() if getattr(row, name) != value]


SAID = re.compile(r'''(?i)(?:secret|passw\w*|passphrase|token|api_?key|private|credential)\w*["']?\s*[=:,]\s*[rbf]?["']([^"'\s]{8,})["']''')
LONG = re.compile(r'''["']([A-Za-z0-9+/_=.-]{24,})["']''')
PUBLIC = re.compile(r'Ed25519PublicKey\.from_public_bytes\(base64\.b64decode\((\w+)\)\)')


def holds_secret(text):
    """Whether a policy's text looks as if it held one. Public keys that only check a signature are none."""
    for name in PUBLIC.findall(text):
        text = re.sub(rf'(?m)^{name}\s*=.*$', '', text)
    # A long value is suspect when it mixes digits, small and capital letters; a UUID or a name does not.
    return bool(SAID.search(text) or '-----BEGIN' in text or re.search(r'://[^/\s"\']+:[^@/\s"\']+@', text)
                or any(re.search(r'\d', v) and re.search('[a-z]', v) and re.search('[A-Z]', v) for v in LONG.findall(text)))


def _look(p):
    """(problems, changes). A problem stops apply."""
    from authentik.core.models import Application, Group, User
    from authentik.flows.models import Flow
    from authentik.policies.models import PolicyBinding
    from authentik.stages.authenticator_webauthn.models import WebAuthnDeviceType
    from authentik.events.models import NotificationTransport
    from authentik.policies.expression.models import ExpressionPolicy
    p, problems, changes = _known(p), [], []
    if not _here(p['expect_base_url']):
        problems.append('this authentik is not the one the profile names (expect_base_url)')
    if {str(t.aaguid).lower() for t in WebAuthnDeviceType.objects.filter(aaguid__in=p['passkey_providers'])} != {v.lower() for v in p['passkey_providers']}:
        problems.append('passkey provider metadata is missing in this authentik')
    group = Group.objects.filter(name=p['caller_group']).first()
    if group is None or not any(not u.is_superuser and u.all_groups().filter(name=p['caller_group']).exists()
                                for u in User.objects.filter(is_active=True, type='service_account')):
        problems.append(f'{p["caller_group"]!r}: it needs an active service account that is no administrator')
    elif not group.roles.filter(name=READER).exists():
        changes.append(f'let {p["caller_group"]!r} read the policies and the event log')
    # The business system's account may read every expression policy: names only, never a value.
    for name, text in ExpressionPolicy.objects.exclude(name__in=[*p.get('looked_at', []), *expressions(p)]).order_by('name').values_list('name', 'expression'):
        if holds_secret(text or ''):
            problems.append(f'policy {name!r} may hold a secret, and the business system could read it: move it out, or name it in looked_at after looking')
    if not Group.objects.filter(name=p['admin_group']).exists():
        problems.append(f'no group {p["admin_group"]!r}')
    if p.get('alert_group') and not (Group.objects.filter(name=p['alert_group']).exists() and NotificationTransport.objects.filter(name=MAIL).exists()):
        problems.append(f'the alert needs the group {p["alert_group"]!r} and the transport {MAIL!r}')
    if not Group.objects.filter(name=p['staff_group']).exists():
        problems.append(f'no group {p["staff_group"]!r}')
    for model, key, fields in _objects(p):
        name, row = next(iter(key.values())), model.objects.filter(**key).first()
        if row is None or _differs(row, fields):
            changes.append(f'{"make" if row is None else "renew"} {model.__name__} {name!r}')
    user = User.objects.filter(uuid=p['account_id']).first() if p['account_id'] else User.objects.filter(username=ACCOUNT).first()
    own = Group.objects.filter(name=OWN_GROUP).first()
    if user is None:
        changes.append(f'make the account {ACCOUNT!r}')
    elif (user.username, user.path, user.type) != (ACCOUNT, ACCOUNT, 'internal') or own is None or not user.groups.filter(pk=own.pk).exists():
        problems.append(f'an account {ACCOUNT!r} exists that this tool did not make, or it was changed')
    if any(u.is_superuser or u.all_groups().filter(name=p['admin_group']).exists() for u in User.objects.filter(type='service_account', groups__name=p['caller_group'])):
        problems.append(f'the business system\'s account must never be an administrator (group {p["admin_group"]!r} or full rights)')
    if own is not None and own.users.exclude(username=ACCOUNT).exists():
        problems.append(f'somebody else is in the group {OWN_GROUP!r}')
    flow = Flow.objects.filter(slug=FLOW).first()
    if flow is not None:
        steps = _steps(flow)
        if [s for s in steps if s[0] in {w[0] for w in WANTED}] != WANTED:
            changes.append('the steps of the flow')
        if any(s[1] in (PASSKEY, LOGIN) and s not in WANTED for s in steps):
            problems.append('the flow has another passkey or login step than ours')
    app = Application.objects.filter(slug=APP).first()
    if app is not None and [(b.policy.name if b.policy_id else None, b.enabled, b.negate, b.failure_result) for b in PolicyBinding.objects.filter(target=app)] \
            != [(APP, True, False, False)]:
        changes.append('the rule of the business system\'s calls')
    return problems, changes


def plan(profile):
    problems, changes = _look(checked(profile))
    return {'problems': problems, 'changes': changes}


def check(profile):
    """[] when everything is in place. Also after every update of authentik."""
    from authentik.events.models import NotificationRule
    from authentik.policies.models import PolicyBinding
    found = sum(_look(checked(profile)), [])
    rule = NotificationRule.objects.filter(name=END_RULE).first()
    if rule is not None and not PolicyBinding.objects.filter(target=rule, enabled=True, policy__name=END_RULE).exists():
        found.append('the rule that ends a window at an event has no policy')
    alert = NotificationRule.objects.filter(name=ALERT_RULE).first()
    if alert is not None and not (PolicyBinding.objects.filter(target=alert, enabled=True, policy__name=ALERT_RULE).exists() and alert.transports.exists()):
        found.append('the alert at the opening of a window has no policy or no transport')
    core = _core()
    user = core['account']()
    if user is not None and not core['running'](core['state_of'](user)) and (user.is_active or user.has_usable_password() or core['sessions'](user).exists()):
        found.append(f'the account {ACCOUNT!r} is not switched off outside a window: close_on_server()')
    return found


def _write_receipt(path, value):
    receipt = Path(path)
    receipt.touch(mode=0o600)
    receipt.write_text(json.dumps(value, indent=2) + '\n', encoding='utf-8')


def apply(profile, receipt_path):
    """Everything beside today's setup: nobody loses anything by it."""
    from django.db import transaction
    from authentik.core.models import Application, Group, User
    from authentik.events.models import NotificationRule, NotificationTransport
    from authentik.flows.models import Flow, FlowStageBinding, Stage
    from authentik.policies.expression.models import ExpressionPolicy
    from authentik.policies.models import PolicyBinding
    from authentik.rbac.models import Role
    from authentik.stages.authenticator_validate.models import AuthenticatorValidateStage
    from authentik.stages.authenticator_webauthn.models import WebAuthnDeviceType
    p = checked(profile)
    problems, todo = _look(p)
    if problems:
        raise RuntimeError('; '.join(problems))
    if Path(receipt_path).exists():
        said = json.loads(Path(receipt_path).read_text(encoding='utf-8'))
        if said['for'] != p['expect_base_url']:
            raise RuntimeError('the receipt was written for another sign-in service')
    else:
        there = [f'{m.__name__} {next(iter(k.values()))}' for m, k, _ in _objects(p) if m.objects.filter(**k).exists()]
        if there:
            raise RuntimeError('these exist already and no receipt says that this tool made them: ' + ', '.join(there))
        _write_receipt(receipt_path, {'for': p['expect_base_url'], 'group': p['caller_group']})
    with transaction.atomic():
        user = User.objects.filter(username=ACCOUNT).first()
        if user is None:
            user = User(username=ACCOUNT, name=ACCOUNT, path=ACCOUNT, type='internal', is_active=False)
            user.set_unusable_password()
            user.save()
        p = _known(p)
        for model, key, fields in _objects(p):
            model.objects.update_or_create(**key, defaults=fields)
        AuthenticatorValidateStage.objects.get(name=PASSKEY).webauthn_allowed_device_types.set(WebAuthnDeviceType.objects.filter(aaguid__in=p['passkey_providers']))
        user.groups.add(Group.objects.get(name=OWN_GROUP))
        flow = Flow.objects.get(slug=FLOW)
        for order, stage, rules, on_plan, again in WANTED:
            step, _ = FlowStageBinding.objects.update_or_create(target=flow, order=order, defaults={
                'stage': Stage.objects.get(name=stage), 'evaluate_on_plan': on_plan, 're_evaluate_policies': again, 'policy_engine_mode': 'all'})
            PolicyBinding.objects.filter(target=step).delete()
            for name, negate, failure in rules:
                PolicyBinding.objects.create(target=step, policy=ExpressionPolicy.objects.get(name=name), order=0, enabled=True, negate=negate,
                                             failure_result=failure, timeout=30)
        rules = [NotificationRule.objects.get(name=name) for name in (END_RULE, *([ALERT_RULE] if p.get('alert_group') else []))]
        for target, name in ((Application.objects.get(slug=APP), APP), *((rule, rule.name) for rule in rules)):
            PolicyBinding.objects.filter(target=target).delete()
            PolicyBinding.objects.create(target=target, policy=ExpressionPolicy.objects.get(name=name), order=0, enabled=True, negate=False,
                                         failure_result=False, timeout=30)
        rules[0].transports.clear()
        for rule in rules[1:]:
            rule.transports.set(NotificationTransport.objects.filter(name=MAIL))
        role, _ = Role.objects.get_or_create(name=READER)
        role.assign_perms(VIEW)
        Group.objects.get(name=p['caller_group']).roles.add(role)
        left = check(p)
        if left:
            raise RuntimeError('not in place, nothing was changed: ' + '; '.join(left))
    return todo


def _mark_moved(value):
    """In the command policy's own text: only while it says True does "close-all" take everybody else's full rights."""
    from authentik.policies.expression.models import ExpressionPolicy
    policy = ExpressionPolicy.objects.get(name=APP)
    policy.expression = re.sub(r'(?m)^MOVED = (True|False)$', f'MOVED = {value!r}', policy.expression, count=1)
    policy.save()


def moved():
    """Whether the full-rights account is the only one with full rights."""
    from authentik.core.models import Group
    return Group.objects.filter(name=OWN_GROUP, is_superuser=True).exists() and _core()['only_way']()


def rollback(receipt_path):
    """Takes away what `apply` made. Refused while nobody else has full rights: `back` first."""
    from django.db import transaction
    from authentik.core.models import Application, Group, User
    from authentik.events.models import NotificationRule
    from authentik.flows.models import Flow, Stage
    from authentik.policies.expression.models import ExpressionPolicy
    from authentik.rbac.models import Role
    said = json.loads(Path(receipt_path).read_text(encoding='utf-8'))
    if not _here(said['for']):
        raise RuntimeError('the receipt was written for another sign-in service')
    if not any(u.is_superuser for u in today()):
        raise RuntimeError('nobody else has full rights: run back(receipt) of the move first')
    close_on_server()
    with transaction.atomic():
        Flow.objects.filter(slug=FLOW).delete()
        Application.objects.filter(slug=APP).delete()
        NotificationRule.objects.filter(name__in=[END_RULE, ALERT_RULE]).delete()
        for stage in Stage.objects.filter(name__in=[DENY, PASSKEY, LOGIN]):
            stage.delete()
        for policy in ExpressionPolicy.objects.filter(name__startswith='full-rights'):
            if policy.expression.startswith(HEAD):
                policy.delete()
        User.objects.filter(username=ACCOUNT, path=ACCOUNT).delete()
        Group.objects.filter(name=OWN_GROUP).delete()
        Role.objects.filter(name=READER).delete()
    return 'rolled back'


# ---------- on the server ----------

def state():
    """The window that is open and the last ones; no secret."""
    core = _core()
    user = core['account']()
    kept = core['state_of'](user)
    kept.pop('before', None)
    return {**kept, 'switched_on': user.is_active, 'sessions': core['sessions'](user).count(), 'only_way_to_full_rights': moved()}


def open_on_server(username, reason, minutes=30):
    """A window without the business system: same flow, own passkey, same end. The business system tells the owner of it."""
    from uuid import uuid4
    from django.db import transaction
    from authentik.core.models import User
    if not str(reason or '').strip():
        raise ValueError('a reason is needed: the owner reads it')
    core = _core()
    with transaction.atomic():
        refused = core['open_window'](core['account'](lock=True), User.objects.filter(username=username).first(), 'server-' + uuid4().hex, minutes,
                                      'server', str(reason).strip()[:280])
        if refused:
            raise RuntimeError({'person': 'not possible: an active person with a passkey from an allowed provider is needed. For a lost one first: '
                                          '`ak create_recovery_key 10 <username>`, then they add a passkey',
                                'administrator': 'not possible: this person is not in the group of the administrators',
                                'open_already': 'a window is open: close_on_server() ends it', 'minutes': f'{LEAST} to {MOST} minutes'}[refused])
    return f'Open {os.environ.get("AUTHENTIK_WEB__BASE_URL", "")}/if/flow/{FLOW}/ as {username} within {START_MINUTES} minutes.'


def close_on_server():
    from django.db import transaction
    core = _core()
    with transaction.atomic():
        user = core['account'](lock=True)
        kept = core['state_of'](user)
        return core['finish'](user, kept, 'server') if core['running'](kept) else {'found': core['wipe'](user)}


def program_token(username, identifier, path):
    """A key for a program, made on the server outside a window: one made inside a window is deleted at its end. The key goes into the file
    `path` (readable by its owner only) and is never printed."""
    from authentik.core.models import Token, TokenIntents, User
    core = _core()
    if core['running'](core['state_of'](core['account']())):
        raise RuntimeError('a window is open: its end would delete the key. Wait for it, or close_on_server()')
    user = User.objects.get(username=username)
    if user.type != 'service_account' or user.is_superuser or core['administrators']().filter(pk=user.pk).exists():
        raise RuntimeError('only for the service account of a program, without full rights')
    if Path(path).exists() or Token.objects.including_expired().filter(identifier=identifier).exists():
        raise RuntimeError('the file or a key of this name exists already')
    file = Path(path)
    file.touch(mode=0o600)
    file.write_text(Token.objects.create(identifier=identifier, user=user, intent=TokenIntents.INTENT_API, expiring=False).key, encoding='utf-8')
    return f'the key {identifier} is in {path}'


# ---------- moving today's administrators over ----------

def today():
    """The people who have full rights today, or had them before the move."""
    from authentik.core.models import User
    core = _core()
    return [u for u in core['superusers']().order_by('username') if u.username not in (ACCOUNT, 'akadmin') and u.is_active
            ] or list(core['administrators']().filter(is_active=True).exclude(username='akadmin').order_by('username'))


def texts_agreed(p):
    """Whether the business system says that the owner agreed its texts: until then nobody could be told of a window."""
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    try:
        said = json.dumps(['unformat-full-rights-texts-2', p['site']], separators=(',', ':')).encode()
        Ed25519PublicKey.from_public_bytes(base64.b64decode(p['public_key'])).verify(base64.b64decode(str(p.get('texts_agreed') or ''), validate=True), said)
        return True
    except Exception:
        return False


def old_invitations():
    """Open invitations an administrator made with today's rights: after the move they open nothing (native_recovery.may_invite)."""
    from authentik.stages.invitation.models import Invitation
    from django.db.models import Q
    from django.utils import timezone
    rows = Invitation.objects.filter(Q(expiring=False) | Q(expires__gt=timezone.now())).exclude(created_by__username=ACCOUNT).select_related('created_by').order_by('name')
    return [f'{r.name} for {(r.fixed_data or {}).get("email") or "nobody by name"}' for r in rows if r.created_by.is_superuser]


def ready(profile):
    """[] when `move` may run: everybody can still sign in as themselves, and both ways to a window were used once."""
    p = checked(profile)
    core, problems = _core(), check(p)
    people = today()
    if not people:
        problems.append('no administrator was found')
    for person in people:
        if person.type not in ('internal', 'external'):
            problems.append(f'{person.username} is a program with full rights: give it a role with only what it needs')
            continue
        if not core['administrators']().filter(pk=person.pk).exists():
            problems.append(f'{person.username} is not in {p["admin_group"]!r}, so no window could be opened for them')
        if not core['own_passkey'](person):
            problems.append(f'{person.username} has no passkey from an allowed provider')
        if not person.all_groups().filter(name=p['staff_group']).exists():
            problems.append(f'{person.username} is not in {p["staff_group"]!r}, so they could not sign in without full rights')
    kept = core['state_of'](core['account']())
    if core['running'](kept):
        problems.append('a window is open')
    for way, what in (('erp', 'the business system'), ('server', 'the server\'s command')):
        if way not in (kept.get('seen') or {}):
            problems.append(f'no window opened by {what} was used and ended yet')
    if not texts_agreed(p):
        problems.append('the owner has not agreed the texts yet, so nobody would be told of a window (texts_agreed: what `full_rights.texts_agreed` of the business system prints)')
    problems += [f'this invitation stops working at the move: {what}. Wait until it is used, or delete it and make it again in a window' for what in old_invitations()]
    return problems


def move(profile, receipt_path):
    """Every other group loses "full rights"; nobody leaves a group, so nothing else changes for them. The way back: `back(receipt)`."""
    from django.db import transaction
    from authentik.core.models import Group
    problems = ready(profile)
    if problems:
        raise RuntimeError('; '.join(problems))
    if Path(receipt_path).exists():
        raise RuntimeError('this receipt exists already; give a new name')
    with transaction.atomic():
        groups = list(Group.objects.select_for_update().filter(is_superuser=True).exclude(name=OWN_GROUP))
        _write_receipt(receipt_path, {'for': profile['expect_base_url'], 'groups': [str(g.pk) for g in groups], 'names': [g.name for g in groups]})
        for group in groups:
            group.is_superuser = False
            group.save(update_fields=['is_superuser'])
        left = [u.username for u in _core()['superusers']() if u.username != ACCOUNT]
        if left or not moved():
            raise RuntimeError('somebody still has full rights, nothing was changed: ' + ', '.join(left))
        _mark_moved(True)
    return [g.name for g in groups]


def back(receipt_path):
    """Today's administrators have full rights again, as before `move`. The business system opens no window until it was told
    with `full_rights.forget_move`; it takes nothing from anybody meanwhile."""
    from django.db import transaction
    from authentik.core.models import Group
    said = json.loads(Path(receipt_path).read_text(encoding='utf-8'))
    if not _here(said['for']):
        raise RuntimeError('the receipt was written for another sign-in service')
    core = _core()
    if core['running'](core['state_of'](core['account']())):
        raise RuntimeError('a window is open: close_on_server() first')
    with transaction.atomic():
        for group in Group.objects.filter(pk__in=said['groups']):
            group.is_superuser = True
            group.save(update_fields=['is_superuser'])
        _mark_moved(False)
    return said['names']

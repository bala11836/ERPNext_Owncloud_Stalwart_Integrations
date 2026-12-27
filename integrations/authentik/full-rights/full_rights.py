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
  event in this service after the end (a notification rule), so also while the business system is down.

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
from pathlib import Path

HEAD = '# Made by integrations/authentik/full-rights/full_rights.py; do not edit here.\n'
ACCOUNT = FLOW = OWN_GROUP = 'full-rights'
APP = 'full-rights-commands'
READER = 'full-rights-reader'
END_RULE = 'full-rights-end'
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


def account(lock=False):
    from authentik.core.models import User
    rows = User.objects.select_for_update() if lock else User.objects
    return rows.filter(username=ACCOUNT).first()


def state_of(user):
    value = (user.attributes or {}).get(STATE)
    return dict(value) if isinstance(value, dict) else {}


def keep(user, state, *fields):
    user.attributes = {**(user.attributes or {}), STATE: state}
    user.save(update_fields=["attributes", *fields])


def running(state):
    return state.get("state") in ("open", "used")


def over(state, at):
    """Whether the window's time is up. What cannot be read is over."""
    try:
        return at >= moment(state["until"] if state["state"] == "used" else state["start_by"])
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
    """The tokens somebody could sign in with. The others are our own ledgers and links."""
    from authentik.core.models import Token, TokenIntents
    return Token.objects.including_expired().filter(intent__in=[TokenIntents.INTENT_API, TokenIntents.INTENT_APP_PASSWORD, TokenIntents.INTENT_RECOVERY])


def snapshot():
    """Who has the rights before a window: what is new after it is taken back."""
    from authentik.core.models import Group
    return {"flagged": sorted(str(g.pk) for g in Group.objects.filter(is_superuser=True)), "giving": sorted(str(g.pk) for g in giving()),
            "people": sorted(u.pk for u in superusers()), "tokens": sorted(str(t.pk) for t in tokens())}


def made_by_account(user, since):
    """The tokens the account made in the window, as the event log has them."""
    from authentik.events.models import Event, EventAction
    found = set()
    for event in Event.objects.filter(action=EventAction.MODEL_CREATED, created__gte=since):
        model = (event.context or {}).get("model") or {}
        if (event.user or {}).get("pk") == user.pk and model.get("model_name") == "token":
            found.add(str(model.get("pk")).replace("-", ""))
    return found


def take_back(user, state):
    """Undo what would keep the rights after the window. Answers what was found, for the owner."""
    from authentik.core.models import Group, GroupParentageNode
    before = state.get("before")
    if not isinstance(before, dict) or not all(isinstance(before.get(k), list) for k in ("flagged", "giving", "people", "tokens")):
        return {"snapshot": "missing", "superusers": sorted(u.username for u in superusers())}
    found = {}
    for group in Group.objects.filter(is_superuser=True):
        if str(group.pk) not in before["flagged"]:
            group.is_superuser = False
            group.save(update_fields=["is_superuser"])
            found.setdefault("groups", []).append(group.name)
    for group in giving():
        if str(group.pk) not in before["giving"]:
            GroupParentageNode.objects.filter(child=group, parent__in=giving()).delete()
            found.setdefault("groups", []).append(group.name)
    for person in superusers():
        if person.pk not in before["people"] and person.pk != user.pk:
            person.groups.remove(*[g for g in giving() if g.users.filter(pk=person.pk).exists()])
            found.setdefault("people", []).append(person.username)
    mine = made_by_account(user, moment(state["opened"]))
    for token in tokens():
        if str(token.pk) in before["tokens"] or token.user_id == user.pk:
            continue
        # A person may have made an app password of their own in the same half hour: listed, not deleted.
        if not token.managed and (str(token.pk).replace("-", "") in mine or token.user.type in ("service_account", "internal_service_account") or token.user.is_superuser):
            found.setdefault("tokens", []).append(token.identifier)
            token.delete()
        else:
            found.setdefault("tokens_left", []).append(token.identifier)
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
    if user.has_usable_password():
        user.set_unusable_password()
        found["password"] = 1
    # Also what somebody wrote on the account, such as a mailbox: nothing but our own record stays.
    user.attributes = {STATE: state_of(user)}
    user.is_active, user.email, user.name = False, "", ACCOUNT
    user.save()
    return {name: number for name, number in found.items() if number}


def finish(user, state, because):
    """The end of a window, for a locked account."""
    found = {**take_back(user, state), **wipe(user)}
    ended = {k: state.get(k) for k in ("id", "person", "name", "minutes", "by", "reason", "opened", "used", "until")}
    ended.update(ended=clock().isoformat(), because=because, found=found)
    seen = {**(state.get("seen") or {}), **({state.get("by"): ended["ended"]} if state.get("used") else {})}
    keep(user, {"state": "closed", "last_issued": state.get("last_issued", 0), "seen": seen, "done": [ended, *(state.get("done") or [])][:KEPT]})
    return ended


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
    if user.is_active or sessions(user).exists():
        wipe(user)
    state.update(state="open", id=number, person=str(person.uuid), name=person.name or person.username, minutes=minutes, by=by, reason=reason,
                 opened=at.isoformat(), start_by=(at + timedelta(minutes=START)).isoformat(), used=None, until=None, before=snapshot())
    keep(user, state)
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
def proven(kind, number, person, minutes, issued, proof):
    import base64
    import json
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    try:
        text = json.dumps(["unformat-full-rights-1", kind, number, person, minutes, issued], separators=(",", ":")).encode()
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
    if not (scheme.lower() == "bearer" and token.strip() and caller is not None and getattr(caller, "is_authenticated", False) and caller.is_active
            and caller.type == "service_account" and not caller.is_superuser and caller.all_groups().filter(name=GROUP).exists()):
        message("FULL_RIGHTS_REFUSED caller")
        return False
    kind, number, person, minutes, issued, proof = (str(query.get(key, "")) for key in ("kind", "id", "person", "minutes", "issued", "proof"))
    if kind not in ("open", "close") or not 0 < len(number) <= 64 or not all(v.isascii() and v.isdigit() and len(v) < 12 for v in (minutes, issued)):
        message("FULL_RIGHTS_REFUSED request")
        return False
    minutes, issued = int(minutes), int(issued)
    # A repeated "close" only takes away, so a wrong clock never keeps a window open; an old "open" is refused.
    if not proven(kind, number, person, minutes, issued, proof) or kind == "open" and abs(clock().timestamp() - issued) > FRESH:
        message("FULL_RIGHTS_REFUSED proof")
        return False
    with transaction.atomic():
        user = account(lock=True)
        state = state_of(user)
        if kind == "close":
            # Only the window that is meant. With none open the account is only put back as it should be.
            if running(state) and state.get("id") != number:
                message("FULL_RIGHTS_REFUSED other")
                return False
            finish(user, state, "closed") if running(state) else wipe(user)
        else:
            if issued <= int(state.get("last_issued") or 0):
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


def _text(rule, p):
    constants = {'KEY': p['public_key'], 'GROUP': p['caller_group'], 'ACCOUNT': ACCOUNT, 'APP': APP, 'LOGIN': LOGIN, 'NAME': p['texts']['name'],
                 'PROVIDERS': sorted(v.lower() for v in p['passkey_providers']), 'LEAST': LEAST, 'MOST': MOST, 'START': START_MINUTES, 'FRESH': 300}
    return HEAD + ''.join(f'{name} = {value!r}\n' for name, value in constants.items()) + CORE + rule


def expressions(p):
    return {'full-rights-begin': _text(BEGIN_RULE, p), 'full-rights-proved': _text(PROVED_RULE, p), 'full-rights-swap': _text(SWAP_RULE, p),
            APP: _text(COMMAND_RULE, p), END_RULE: _text(END_RULE_TEXT, p)}


def checked(profile):
    """The profile, or ValueError naming every problem."""
    problems, p = [], dict(profile)
    if not isinstance(p.get('expect_base_url'), str) or not p['expect_base_url'].startswith('https://'):
        problems.append('expect_base_url: the https address of the sign-in service this profile is for')
    for key, what in (('caller_group', 'the group of the business system\'s service account'), ('staff_group', 'the group everybody who signs in is in')):
        if not isinstance(p.get(key), str) or not p[key].strip():
            problems.append(f'{key}: {what}')
    if not isinstance(p.get('passkey_providers'), list) or not p['passkey_providers'] or not all(isinstance(v, str) and len(v) == 36 for v in p['passkey_providers']):
        problems.append('passkey_providers: the aaguid values of integrations/authentik/passkey-providers.json')
    texts = p.get('texts')
    if not isinstance(texts, dict) or not all(isinstance(texts.get(k), str) and texts[k].strip() for k in ('title', 'refused', 'name')) or '{name}' not in str(texts.get('name')):
        problems.append('texts: title, refused and name (with {name}), as the owner agreed them')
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


def _look(p):
    """(problems, changes). A problem stops apply."""
    from authentik.core.models import Application, Group, User
    from authentik.flows.models import Flow
    from authentik.policies.models import PolicyBinding
    from authentik.stages.authenticator_webauthn.models import WebAuthnDeviceType
    problems, changes = [], []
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
    if not Group.objects.filter(name=p['staff_group']).exists():
        problems.append(f'no group {p["staff_group"]!r}')
    for model, key, fields in _objects(p):
        name, row = next(iter(key.values())), model.objects.filter(**key).first()
        if row is None or _differs(row, fields):
            changes.append(f'{"make" if row is None else "renew"} {model.__name__} {name!r}')
    user = User.objects.filter(username=ACCOUNT).first()
    own = Group.objects.filter(name=OWN_GROUP).first()
    if user is None:
        changes.append(f'make the account {ACCOUNT!r}')
    elif (user.path, user.type) != (ACCOUNT, 'internal') or own is None or not user.groups.filter(pk=own.pk).exists():
        problems.append(f'an account {ACCOUNT!r} exists that this tool did not make')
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
    from authentik.events.models import NotificationRule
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
        for model, key, fields in _objects(p):
            model.objects.update_or_create(**key, defaults=fields)
        AuthenticatorValidateStage.objects.get(name=PASSKEY).webauthn_allowed_device_types.set(WebAuthnDeviceType.objects.filter(aaguid__in=p['passkey_providers']))
        user = User.objects.filter(username=ACCOUNT).first()
        if user is None:
            user = User(username=ACCOUNT, name=ACCOUNT, path=ACCOUNT, type='internal', is_active=False)
            user.set_unusable_password()
            user.save()
        user.groups.add(Group.objects.get(name=OWN_GROUP))
        flow = Flow.objects.get(slug=FLOW)
        for order, stage, rules, on_plan, again in WANTED:
            step, _ = FlowStageBinding.objects.update_or_create(target=flow, order=order, defaults={
                'stage': Stage.objects.get(name=stage), 'evaluate_on_plan': on_plan, 're_evaluate_policies': again, 'policy_engine_mode': 'all'})
            PolicyBinding.objects.filter(target=step).delete()
            for name, negate, failure in rules:
                PolicyBinding.objects.create(target=step, policy=ExpressionPolicy.objects.get(name=name), order=0, enabled=True, negate=negate,
                                             failure_result=failure, timeout=30)
        for target, name in ((Application.objects.get(slug=APP), APP), (NotificationRule.objects.get(name=END_RULE), END_RULE)):
            PolicyBinding.objects.filter(target=target).delete()
            PolicyBinding.objects.create(target=target, policy=ExpressionPolicy.objects.get(name=name), order=0, enabled=True, negate=False,
                                         failure_result=False, timeout=30)
        NotificationRule.objects.get(name=END_RULE).transports.clear()
        role, _ = Role.objects.get_or_create(name=READER)
        role.assign_perms(VIEW)
        Group.objects.get(name=p['caller_group']).roles.add(role)
        left = check(p)
        if left:
            raise RuntimeError('not in place, nothing was changed: ' + '; '.join(left))
    return todo


def moved():
    """Whether the full-rights account is the only one with full rights."""
    from authentik.core.models import Group
    return not Group.objects.filter(is_superuser=True).exclude(name=OWN_GROUP).exists() and Group.objects.filter(name=OWN_GROUP, is_superuser=True).exists()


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
    if not any(u.is_superuser for u in administrators()):
        raise RuntimeError('nobody else has full rights: run back(receipt) of the move first')
    close_on_server()
    with transaction.atomic():
        Flow.objects.filter(slug=FLOW).delete()
        Application.objects.filter(slug=APP).delete()
        NotificationRule.objects.filter(name=END_RULE).delete()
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
                                'open_already': 'a window is open: close_on_server() ends it', 'minutes': f'{LEAST} to {MOST} minutes'}[refused])
    return f'Open {os.environ.get("AUTHENTIK_WEB__BASE_URL", "")}/if/flow/{FLOW}/ as {username} within {START_MINUTES} minutes.'


def close_on_server():
    from django.db import transaction
    core = _core()
    with transaction.atomic():
        user = core['account'](lock=True)
        kept = core['state_of'](user)
        return core['finish'](user, kept, 'server') if core['running'](kept) else {'found': core['wipe'](user)}


# ---------- moving today's administrators over ----------

def administrators():
    """The people who have full rights today, or had them before the move."""
    from authentik.core.models import User
    core = _core()
    return [u for u in core['superusers']().order_by('username') if u.username not in (ACCOUNT, 'akadmin') and u.is_active
            ] or list(User.objects.filter(groups__name='authentik Admins', is_active=True).exclude(username='akadmin').order_by('username'))


def ready(profile):
    """[] when `move` may run: everybody can still sign in as themselves, and both ways to a window were used once."""
    p = checked(profile)
    core, problems = _core(), check(p)
    people = administrators()
    if not people:
        problems.append('no administrator was found')
    for person in people:
        if person.type not in ('internal', 'external'):
            problems.append(f'{person.username} is a program with full rights: give it a role with only what it needs')
            continue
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
    return [g.name for g in groups]


def back(receipt_path):
    """Today's administrators have full rights again, as before `move`."""
    from django.db import transaction
    from authentik.core.models import Group
    said = json.loads(Path(receipt_path).read_text(encoding='utf-8'))
    if not _here(said['for']):
        raise RuntimeError('the receipt was written for another sign-in service')
    with transaction.atomic():
        for group in Group.objects.filter(pk__in=said['groups']):
            group.is_superuser = True
            group.save(update_fields=['is_superuser'])
    return said['names']

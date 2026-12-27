"""Nobody opens another person's content by a change in the sign-in service (authentik 2026.8.7).

Run in `ak shell` with a private profile (README.md): plan, apply (with a receipt), check, rollback. It
1. switches "impersonate" off, for the whole sign-in service;
2. when the owner's setting says so (`on`), lets the mail claim name a mailbox only when the business system signed "this person, this mailbox" (Ed25519; the private
   key never leaves the business system). A field somebody typed, a renamed account or a copied proof gives no mail;
3. refuses the mail and the chat claim to a session that acts as somebody else, should "impersonate" ever be on again;
4. offers Drive a claim `roles`: Admin only for the person the business system signed for;
5. makes the application through which the business system stores its signatures (`check_access`, as browser-block), and lets
   that account read, not change, the claims' rules and the event log, so it notices what is altered.
Whoever may edit the claims' rules can still change them: that is noticed, not prevented. Written with AI assistance (Claude).
"""
import base64
import json
import os
import re
from pathlib import Path

HEAD = '# Made by integrations/authentik/content-guard/content_guard.py; do not edit here.\n'
MAIL, CHAT, DRIVE = 'Office mail identity mapping', 'Chat name', 'unformat-drive-roles'
APP = POLICY = 'content-guard-commands'
READER = 'content-guard-reader'
VIEW = ['authentik_providers_oauth2.view_scopemapping', 'authentik_events.view_event']

# One text for the claims and the command: they run the same check. No name outside of it is used.
PROOF = '''
def proven(user, kind, value):
    """Whether the business system signed this value for this very person. An error is a no."""
    import base64
    import json
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    try:
        said = (user.attributes or {}).get("unformat_content_proof")
        text = json.dumps(["unformat-content-1", kind, str(user.uuid), value], separators=(",", ":")).encode()
        Ed25519PublicKey.from_public_bytes(base64.b64decode(KEY)).verify(base64.b64decode(said[kind], validate=True), text)
        return isinstance(value, str)
    except Exception:
        return False


def acting(token, user):
    """The session stays the administrator's own when they act as somebody else ("impersonate")."""
    owner = getattr(getattr(token, "session", None), "user", None)
    return owner is not None and owner.pk != user.pk
'''

MODE = '''
def signed_mode(account):
    """The setting the business system signed on this account, "" for none. "off" and "watch" name when they end; "on" never does.
    An end more than two hours away comes from a wrong clock and does not count."""
    import time
    text = (account.attributes or {}).get("unformat_content_mode")
    word, _, until = str(text).partition(" ")
    if word not in ("off", "watch", "on") or not (until.isascii() and until.isdigit() and len(until) < 12) or not proven(account, "mode", text):
        return ""
    return word if word == "on" or 0 < int(until) - time.time() <= 7200 else ""


def mailbox_mode():
    """The owner's setting: "off", "watch" or "on". Missing, altered or old is "on", so an old signature put back opens nothing for long."""
    from authentik.core.models import User
    said = set()
    for account in User.objects.filter(type="service_account", is_active=True):
        value = signed_mode(account)
        if value and account.all_groups().filter(name=GROUP).exists():
            said.add(value)
    return "on" if not said or "on" in said else "watch" if "watch" in said else "off"
'''

NOBODY = '''
# Discovery evaluates the mappings for the anonymous user to list the claims: no claim instead of an error there.
user = request.user
if user is None or not user.is_authenticated or user.username == "AnonymousUser":
    return {}
if acting(token, user):
    raise ValueError("Nobody opens this as somebody else")
'''

MAIL_RULE = MODE + NOBODY + '''mailbox = user.attributes.get("office_mailbox")
if not mailbox:
    raise ValueError("No office mailbox assigned to this identity")
if KEY and not proven(user, "mailbox", mailbox) and mailbox_mode() == "on":
    raise ValueError("The business system has not approved this mailbox for this identity")
return {"office_mailbox": mailbox}
'''

CHAT_RULE = NOBODY + '''name = user.attributes.get("chat_name")
if not name:
    raise ValueError("No chat name assigned to this identity")
return {"chat_name": name}
'''

DRIVE_RULE = NOBODY + '''return {"roles": ["ocisAdmin" if KEY and proven(user, "drive_admin", "yes") else "ocisUser"]}
'''

COMMAND_RULE = '''
def command(request, message):
    """The business system's call: store what it signed. Anything else that evaluates the application is refused."""
    from django.db import transaction
    from authentik.core.models import Application, User
    http, obj = request.http_request, request.obj
    if (http is None or request.context.get("flow_plan") is not None or not isinstance(obj, Application) or obj.slug != "content-guard-commands"
            or not str(getattr(http, "path", "")).endswith("/core/applications/content-guard-commands/check_access/")):
        return False
    # The header is the lock: a link or a page of another site can carry somebody's cookie, never this header.
    scheme, _, token = str(http.META.get("HTTP_AUTHORIZATION", "")).partition(" ")
    caller, query = getattr(http, "user", None), getattr(http, "GET", {})
    if not (scheme.lower() == "bearer" and token.strip() and caller is not None and getattr(caller, "is_authenticated", False) and caller.is_active
            and caller.type == "service_account" and not caller.is_superuser and caller.all_groups().filter(name=GROUP).exists()):
        message("CONTENT_GUARD_REFUSED caller")
        return False
    kind, value, proof, number = (str(query.get(key, "")) for key in ("kind", "value", "proof", "person"))
    if kind not in ("mailbox", "drive_admin", "mode") or (kind == "mode" and number != str(caller.pk)) or not (number.isascii() and number.isdigit() and len(number) < 12) or len(value) > 254:
        message("CONTENT_GUARD_REFUSED request")
        return False
    with transaction.atomic():
        person = User.objects.select_for_update().filter(pk=int(number)).first()
        if person is None:
            message("CONTENT_GUARD_REFUSED person")
            return False
        attributes = dict(person.attributes or {})
        kept = attributes.get("unformat_content_proof")
        attributes["unformat_content_proof"] = {**(kept if isinstance(kept, dict) else {}), kind: proof}
        if kind == "mailbox":
            attributes["office_mailbox"] = value
        if kind == "mode":
            attributes["unformat_content_mode"] = value
        person.attributes = attributes
        # Not only the caller's word: what is stored is what the signature says. An empty mailbox is signed too.
        if not proven(person, kind, value):
            message("CONTENT_GUARD_REFUSED proof")
            return False
        if kind == "mailbox" and not value:
            attributes.pop("office_mailbox")
        person.save(update_fields=["attributes"])
    message("CONTENT_GUARD_OK")
    return True


return command(request, ak_message)
'''



def _text(rule, key, group=None):
    return HEAD + f'KEY = {key!r}\n' + (f'GROUP = {group!r}\n' if group else '') + PROOF + rule


def expressions(profile):
    """{mapping: (scope, expression)}. With `signed_only` the owner's setting decides; without it no mailbox is checked."""
    key = profile['public_key']
    out = {MAIL: ('office_mail', _text(MAIL_RULE, key if profile['signed_only'] else '', profile['caller_group']))}
    if profile['chat']:
        out[CHAT] = ('chat', _text(CHAT_RULE, ''))
    if profile['drive_providers']:
        out[DRIVE] = ('profile', _text(DRIVE_RULE, key))
    return out


def checked(profile):
    """The profile, or ValueError naming every problem."""
    problems, p = [], {'public_key': '', 'signed_only': False, 'chat': True, 'drive_providers': [], 'replace': [], **profile}
    if not isinstance(p.get('expect_base_url'), str) or not p['expect_base_url'].startswith('https://'):
        problems.append('expect_base_url: the https address of the sign-in service this profile is for')
    if not isinstance(p.get('caller_group'), str) or not p['caller_group'].strip():
        problems.append('caller_group: the group of the business system\'s service account')
    if not isinstance(p.get('mail_providers'), list) or not p['mail_providers'] or not all(isinstance(v, str) and v for v in p['mail_providers']):
        problems.append('mail_providers: the names of the mail application\'s providers')
    for key in ('drive_providers', 'replace'):
        if not isinstance(p[key], list) or not all(isinstance(v, str) and v for v in p[key]):
            problems.append(f'{key}: a list of names')
    for key in ('chat', 'signed_only'):
        if not isinstance(p[key], bool):
            problems.append(f'{key}: true or false')
    try:
        if len(base64.b64decode(p['public_key'], validate=True)) != 32:
            raise ValueError
    except (TypeError, ValueError):
        problems.append('public_key: what `content_guard.public_key` of the business system prints')
    if problems:
        raise ValueError('; '.join(problems))
    return p


def _tenant():
    from authentik.tenants.utils import get_current_tenant
    return get_current_tenant()


def _here(url):
    return os.environ.get('AUTHENTIK_WEB__BASE_URL', '').rstrip('/') == url.rstrip('/')


SPREADS = re.compile(r'\*\*|\.update\(|group_attributes|\bexec\(|\beval\(')


def _others(provider, claim, ours):
    """Other mappings of this provider that could give the claim: of two that give one name the later wins."""
    from authentik.providers.oauth2.models import ScopeMapping
    return [m.name for m in ScopeMapping.objects.filter(provider=provider)
            if m.name != ours and (claim in (m.expression or '') or SPREADS.search(re.sub(r'(?m)^\s*#.*$', '', m.expression or '')))]


def setting_said(profile):
    """Whether the business system has signed the owner's setting here. Without it every mailbox would need a signature."""
    from authentik.core.models import User
    space = {}
    exec(compile(f'KEY = {profile["public_key"]!r}\n{PROOF}{MODE}', 'proof', 'exec'), space)
    return any(space['signed_mode'](u) and u.all_groups().filter(name=profile['caller_group']).exists()
               for u in User.objects.filter(is_active=True, type='service_account'))


def _look(p):
    """(problems, changes). A problem stops apply."""
    from authentik.core.models import Application, Group, User
    from authentik.policies.expression.models import ExpressionPolicy
    from authentik.policies.models import PolicyBinding
    from authentik.providers.oauth2.models import OAuth2Provider, ScopeMapping
    problems, changes = [], []
    if not _here(p['expect_base_url']):
        problems.append('this authentik is not the one the profile names (expect_base_url)')
    if _tenant().impersonation:
        changes.append('switch "impersonate" off')
    group = Group.objects.filter(name=p['caller_group']).first()
    if group is None:
        problems.append(f'no group {p["caller_group"]!r}')
    elif not any(not u.is_superuser and u.all_groups().filter(name=p['caller_group']).exists()
                 for u in User.objects.filter(is_active=True, type='service_account')):
        problems.append(f'nobody in {p["caller_group"]!r} may call: it needs an active service account that is no administrator')
    elif not group.roles.filter(name=READER).exists():
        changes.append(f'let {p["caller_group"]!r} read the claims\' rules and the event log')
    wanted = expressions(p)
    for name, (scope, text) in wanted.items():
        found = ScopeMapping.objects.filter(name=name).first()
        if found is None or found.expression != text or found.scope_name != scope:
            changes.append(f'{"make" if found is None else "renew"} the mapping {name!r}')
            if found is not None and not (found.expression or '').startswith(HEAD) and name not in p['replace']:
                problems.append(f'the mapping {name!r} is not ours yet: read it, then name it in `replace`')
    for key, claim, mapping in (('mail_providers', 'office_mailbox', MAIL), ('drive_providers', 'roles', DRIVE)):
        for name in p[key]:
            provider = OAuth2Provider.objects.filter(name=name).first()
            if provider is None:
                problems.append(f'no OAuth2 provider {name!r}')
                continue
            if _others(provider, claim, mapping):
                problems.append(f'other mappings of {name!r} could give {claim}: ' + ', '.join(_others(provider, claim, mapping)))
            if not provider.property_mappings.filter(name=mapping).exists():
                changes.append(f'give {mapping!r} to {name!r}')
    if p['signed_only'] and not setting_said(p):
        problems.append('the business system has not stored the owner\'s setting, or not for an hour (content_guard.start there; is its job running?)')
    policy = ExpressionPolicy.objects.filter(name=POLICY).first()
    text = _text(COMMAND_RULE, p['public_key'], p['caller_group'])
    if policy is not None and not policy.expression.startswith(HEAD):
        problems.append(f'a policy {POLICY} exists that this tool did not make')
    app = Application.objects.filter(slug=APP).first()
    if policy is None or policy.expression != text or policy.execution_logging or app is None or app.provider_id \
            or app.policy_engine_mode != 'all' or [(b.policy_id, b.enabled, b.negate, b.failure_result)
                                                   for b in PolicyBinding.objects.filter(target=app)] != [(policy.pk, True, False, False)]:
        changes.append(f'the application {APP} for the business system\'s calls')
    return problems, changes


def plan(profile):
    problems, changes = _look(checked(profile))
    return {'problems': problems, 'changes': changes}


def check(profile):
    """[] when everything is in place. Also after every update of authentik."""
    return sum(_look(checked(profile)), [])


def _before():
    from authentik.providers.oauth2.models import ScopeMapping
    found = {m.name: {'expression': m.expression, 'scope_name': m.scope_name} for m in ScopeMapping.objects.filter(name__in=[MAIL, CHAT, DRIVE])}
    return {'impersonation': bool(_tenant().impersonation), 'mappings': found, 'given': []}


def _follow(said, p):
    """The receipt with what a provider had that it does not know yet; what it already says stays."""
    from authentik.providers.oauth2.models import OAuth2Provider
    for name in dict.fromkeys(p['mail_providers'] + p['drive_providers']):
        if name not in said['providers']:
            said['providers'].append(name)
            said['before']['given'] += [[name, mapping] for mapping in (MAIL, DRIVE)
                                        if OAuth2Provider.objects.filter(name=name, property_mappings__name=mapping).exists()]
    return said


def apply(profile, receipt_path):
    from django.db import transaction
    from authentik.core.models import Application, Group
    from authentik.policies.expression.models import ExpressionPolicy
    from authentik.policies.models import PolicyBinding
    from authentik.providers.oauth2.models import OAuth2Provider, ScopeMapping
    from authentik.rbac.models import Role
    p = checked(profile)
    problems, todo = _look(p)
    if problems:
        raise RuntimeError('; '.join(problems))
    receipt = Path(receipt_path)
    said = json.loads(receipt.read_text(encoding='utf-8')) if receipt.exists() else {
        'for': p['expect_base_url'], 'group': p['caller_group'], 'providers': [], 'before': _before()}
    if said['for'] != p['expect_base_url']:
        raise RuntimeError('the receipt was written for another sign-in service')
    receipt.touch(mode=0o600)                     # a rerun keeps the first before-state and adds only new providers
    receipt.write_text(json.dumps(_follow(said, p), indent=2) + '\n', encoding='utf-8')
    with transaction.atomic():
        tenant = _tenant()
        tenant.impersonation = False
        tenant.save()
        for name, (scope, text) in expressions(p).items():
            ScopeMapping.objects.update_or_create(name=name, defaults={'scope_name': scope, 'expression': text})
        for key, mapping in (('mail_providers', MAIL), ('drive_providers', DRIVE)):
            for name in p[key]:
                OAuth2Provider.objects.get(name=name).property_mappings.add(ScopeMapping.objects.get(name=mapping))
        role, _ = Role.objects.get_or_create(name=READER)
        role.assign_perms(VIEW)
        Group.objects.get(name=p['caller_group']).roles.add(role)
        policy, _ = ExpressionPolicy.objects.update_or_create(name=POLICY, defaults={
            'expression': _text(COMMAND_RULE, p['public_key'], p['caller_group']), 'execution_logging': False})
        app, _ = Application.objects.update_or_create(slug=APP, defaults={
            'name': 'Content guard: the business system\'s calls', 'provider': None, 'meta_launch_url': '', 'policy_engine_mode': 'all'})
        PolicyBinding.objects.filter(target=app).delete()
        PolicyBinding.objects.create(target=app, policy=policy, order=0, enabled=True, negate=False, failure_result=False)
        left = sum(_look(p), [])
        if left:
            raise RuntimeError('not in place, nothing was changed: ' + '; '.join(left))
    return todo


def rollback(receipt_path):
    """Everything as the receipt found it, also "impersonate". The signatures on the people stay: nothing reads them then."""
    from django.db import transaction
    from authentik.core.models import Application
    from authentik.policies.expression.models import ExpressionPolicy
    from authentik.providers.oauth2.models import OAuth2Provider, ScopeMapping
    from authentik.rbac.models import Role
    said = json.loads(Path(receipt_path).read_text(encoding='utf-8'))
    if not _here(said['for']):
        raise RuntimeError('the receipt was written for another sign-in service')
    before = said['before']
    with transaction.atomic():
        for name in said['providers']:
            for mapping in (MAIL, DRIVE):
                found = ScopeMapping.objects.filter(name=mapping).first()
                provider = OAuth2Provider.objects.filter(name=name).first()
                if found is not None and provider is not None and [name, mapping] not in before['given']:
                    provider.property_mappings.remove(found)
        for name in (MAIL, CHAT, DRIVE):
            if name in before['mappings']:
                ScopeMapping.objects.update_or_create(name=name, defaults=before['mappings'][name])
            else:
                for found in ScopeMapping.objects.filter(name=name):
                    if (found.expression or '').startswith(HEAD):
                        found.delete()
        for model, field, name in ((Application, 'slug', APP), (ExpressionPolicy, 'name', POLICY), (Role, 'name', READER)):
            for row in model.objects.filter(**{field: name}):
                row.delete()
        tenant = _tenant()
        tenant.impersonation = before['impersonation']
        tenant.save()
    return 'rolled back'

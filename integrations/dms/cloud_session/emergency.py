"""One emergency account in Paperless-ngx, and no other superuser (made against 3.4.2).

A Paperless superuser sees every document. So nobody has it in daily work: one account holds it, it is off, its password is
with the owner, and it opens only from the server, for a limited time, through an address that works once. This module
* makes that account, off and without a password, after every migrate (`apps.py`). So there is always a superuser and a user:
  Paperless then makes neither one of its own at a restart nor the first person who signs in to a new installation;
* refuses to save anybody else as a superuser, and refuses the account itself outside its time;
* takes the password only on that page, at most five times, and ties the session to its opening: no Basic sign-in, no old session;
* is run by the operator in Paperless's own shell: `state`, `plan`, `apply`, `rollback`, `open_for`, `close` (README.md).
Written with AI assistance (Claude).
"""
import contextlib
import contextvars
import hashlib
import hmac
import html
import json
import logging
import os
import secrets
import time
from pathlib import Path

NAME = 'emergency-access'
PAGE = '/cloud-emergency/'
MINUTES, LONGEST = 60, 240
TRIES = 5
USER_RIGHTS = ('add_user', 'change_user', 'add_group', 'change_group')     # with one of these, a password of somebody else
TEXTS = {'title': 'Emergency sign-in', 'label': 'Password', 'button': 'Sign in', 'wrong': 'This password is not right. Try again.'}
log = logging.getLogger('paperless.auth')
_restoring = []
_ours = contextvars.ContextVar('cloud_emergency', default=False)     # our own page asks, or a session made by it


def _users():
    from django.contrib.auth.models import User
    return User.objects


def _file():
    from django.conf import settings
    return Path(settings.DATA_DIR) / 'cloud-emergency.json'


def _window():
    """The open time, or {}. A file that cannot be read is no open time."""
    try:
        found = json.loads(_file().read_text(encoding='utf-8'))
        return found if isinstance(found, dict) and isinstance(found.get('until'), (int, float)) else {'until': 0}
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        return {'until': 0}


def _write(window):
    path = _file()
    new = path.with_suffix('.new')
    new.write_text(json.dumps(window), encoding='utf-8')
    os.chmod(new, 0o600)
    os.replace(new, path)


def is_open():
    return _window().get('until', 0) > time.time()


# ---------- the locks ----------

def ensure():
    """The account, off. It never changes a password; a restart ends an open time."""
    from django.contrib.auth.models import User
    if _window():
        close()      # first, by its number: it may have another name now
    user = _users().filter(username=NAME).first()
    if user is None:
        user = User(username=NAME, is_superuser=True, is_staff=True, is_active=False)
        user.set_unusable_password()
        with _restore():
            user.save()
        log.warning('The emergency account was made; it is off and has no password')
    else:
        close()
    return user


def guard(sender, instance, **_):
    """Nobody but the emergency account becomes a superuser. Whoever is one already is left alone here: `apply` ends that."""
    from django.core.exceptions import PermissionDenied
    account = _users().filter(username=NAME).first()
    if account is not None and (instance.pk == account.pk) != (instance.username == NAME) or account is None and instance.username == NAME and not _restoring:
        log.critical('Refused: another name or number for the emergency account')
        raise PermissionDenied('The emergency account keeps its name and number')
    if instance.is_superuser and instance.username != NAME and not _restoring \
            and not _users().filter(pk=instance.pk, is_superuser=True).exists():
        log.critical('Refused: %s was to become a superuser', instance.username)
        raise PermissionDenied('Only the emergency account is a superuser')


def keep(sender, instance, **_):
    """The account stays: another one under its name could have somebody else's password."""
    from django.core.exceptions import PermissionDenied
    if instance.username == NAME:
        log.critical('Refused: the emergency account was to be deleted')
        raise PermissionDenied('The emergency account stays')


def install():
    """Called once, when Paperless starts."""
    from django.contrib.auth.backends import ModelBackend
    from django.contrib.auth.base_user import AbstractBaseUser
    from django.contrib.auth.models import User
    from django.db.models.signals import post_migrate, pre_delete, pre_save
    from django.apps import apps
    pre_save.connect(guard, sender=User, weak=False, dispatch_uid='cloud-emergency')
    pre_delete.connect(keep, sender=User, weak=False, dispatch_uid='cloud-emergency')
    post_migrate.connect(lambda **_: ensure(), sender=apps.get_app_config('auth'), weak=False, dispatch_uid='cloud-emergency')
    before = ModelBackend.user_can_authenticate
    if not getattr(before, 'cloud', False):
        def user_can_authenticate(self, user):
            if getattr(user, 'username', None) == NAME and not (_ours.get() and is_open()):
                return False
            return before(self, user)
        user_can_authenticate.cloud = True
        ModelBackend.user_can_authenticate = user_can_authenticate
        ModelBackend.get_user = _as_ours(ModelBackend.get_user)
        made = AbstractBaseUser._get_session_auth_hash

        def session_hash(self, secret=None):
            found = made(self, secret=secret)
            if getattr(self, 'username', None) != NAME:
                return found
            return hashlib.sha256(f'{found}:{_window().get("id", secrets.token_hex(16))}'.encode()).hexdigest()
        AbstractBaseUser._get_session_auth_hash = session_hash


def _as_ours(call):
    def wrapped(*args, **more):
        before = _ours.set(True)
        try:
            return call(*args, **more)
        finally:
            _ours.reset(before)
    return wrapped


def _try(window):
    """Which try this is, or None after the last. Each is a file of its own that only one request can make, so tries at once count too."""
    for number in range(1, TRIES + 1):
        try:
            _file().with_name(f'cloud-emergency-{window["id"]}.{number}').open('x').close()
            return number
        except FileExistsError:
            continue
    return None


# ---------- opening it ----------

def open_for(minutes=MINUTES):
    """The address for the owner, who types the password. It works once; the account closes itself after the time."""
    if not isinstance(minutes, int) or not 0 < minutes <= LONGEST:
        raise ValueError(f'1 to {LONGEST} minutes')
    user = ensure()
    if not user.has_usable_password():
        raise RuntimeError('The account has no password yet: manage.py changepassword ' + NAME)
    token = secrets.token_urlsafe(32)
    _write({'until': time.time() + minutes * 60, 'token': hashlib.sha256(token.encode()).hexdigest(), 'id': secrets.token_hex(16),
            'account': user.pk, 'superusers': [u.pk for u in _others()]})
    _users().filter(pk=user.pk).update(is_active=True)
    log.critical('The emergency account is open for %s minutes', minutes)
    return PAGE + token


def close():
    """Off, whatever it opened for itself included."""
    from rest_framework.authtoken.models import Token
    window = _window()
    opened = bool(window)
    if window.get('account'):
        # Whatever got past the locks above, by a direct change of the table: nobody keeps the rights beyond the hour.
        if _users().filter(pk=window['account']).exclude(username=NAME).exists():
            log.critical('The emergency account had another name; it has its own again')
            _users().filter(username=NAME).exclude(pk=window['account']).update(username=f'{NAME}-{secrets.token_hex(4)}', is_superuser=False, is_active=False)
            _users().filter(pk=window['account']).update(username=NAME)
        for made in _others():
            if made.pk not in window['superusers']:
                log.critical('Ended: %s became a superuser while the emergency account was open', made.username)
                Token.objects.filter(user=made).delete()
                _users().filter(pk=made.pk).update(is_superuser=False, is_staff=False)
    Token.objects.filter(user__username=NAME).delete()
    _users().filter(username=NAME).update(is_active=False)
    _file().unlink(missing_ok=True)
    for tried in _file().parent.glob('cloud-emergency-*.[0-9]'):
        tried.unlink(missing_ok=True)
    if opened:
        log.critical('The emergency account is closed')
        for line in check():
            log.critical('After the emergency account was open: %s', line)
    return 'closed'


def _page(token, wrong=False, status=200):
    from django.http import HttpResponse
    t = {k: html.escape(v) for k, v in TEXTS.items()}
    answer = HttpResponse(
        f'<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>{t["title"]}</title>'
        f'<body style="font:16px sans-serif;max-width:22rem;margin:4rem auto;padding:0 1rem"><h1 style="font-size:1.3rem">{t["title"]}</h1>'
        + (f'<p role="alert">{t["wrong"]}</p>' if wrong else '') +
        f'<form method="post" action="{PAGE}{html.escape(token)}"><label>{t["label"]}<br><input name="password" type="password" '
        f'autocomplete="off" required autofocus style="width:100%;padding:.5rem"></label><p><button style="padding:.5rem 1rem">{t["button"]}</button></form>',
        status=status)
    answer['Cache-Control'] = 'no-store'
    answer['Referrer-Policy'] = 'no-referrer'
    return answer


def respond(request):
    """The middleware asks at every request: the page's answer, or None for everything else. An ended time is closed here."""
    from django.contrib.auth import authenticate, login
    from django.http import HttpResponseNotFound, HttpResponseRedirect
    window = _window()
    if window and window['until'] <= time.time():
        close()
        window = {}
    if not request.path.startswith(PAGE):
        return None
    token = request.path[len(PAGE):]
    if not window.get('token') or not hmac.compare_digest(hashlib.sha256(token.encode()).hexdigest(), window['token']):
        return HttpResponseNotFound()
    if request.method != 'POST':
        return _page(token)
    # Counted before the password is looked at, so two tries at once are two tries.
    tried = _try(window)
    if tried is None:
        return HttpResponseNotFound()
    user = _as_ours(authenticate)(request, username=NAME, password=str(request.POST.get('password', '')))
    if user is None or user.username != NAME:
        log.critical('The emergency account: a wrong password')
        if tried >= TRIES:
            close()
            return HttpResponseNotFound()
        return _page(token, wrong=True, status=403)
    _write({k: v for k, v in window.items() if k != 'token'})      # the address worked once
    login(request, user)
    log.critical('The emergency account signed in')
    return HttpResponseRedirect('/')


# ---------- an installation that has named superusers ----------

def _others():
    return list(_users().filter(is_superuser=True).exclude(username=NAME).order_by('username'))


def check():
    """[] when nobody but the emergency account can see every document or give themselves the right to."""
    out = [f'{u.username} is a superuser' for u in _others()]
    account = _users().filter(username=NAME).first()
    if account is None or not account.is_superuser:
        out.append('there is no emergency account')
    elif not account.has_usable_password():
        out.append('the emergency account has no password: manage.py changepassword ' + NAME)
    elif account.is_active and not is_open():
        out.append('the emergency account is on outside its time')
    for u in _users().filter(is_active=True, is_superuser=False):
        if any(u.has_perm('auth.' + right) for right in USER_RIGHTS):
            out.append(f'{u.username} may change people or groups')
    return out


def state():
    return {'open': is_open(), 'to_do': check()}


def plan(group='office'):
    return [f'{u.username}: superuser no more, a member of {group!r}' for u in _others()]


def apply(receipt_path, group='office'):
    """Every named superuser becomes an ordinary person: they see their own documents and those shared with them."""
    from django.contrib.auth.models import Group
    from django.db import transaction
    account = _users().filter(username=NAME).first()
    if account is None or not account.has_usable_password():
        raise RuntimeError('First the emergency account and its password, or nobody could administer Paperless')
    office, todo, receipt = Group.objects.get(name=group), plan(group), Path(receipt_path)
    was = json.loads(receipt.read_text(encoding='utf-8')) if receipt.exists() else {}      # a rerun keeps the first before-state
    for u in _others():
        was.setdefault(str(u.pk), {'username': u.username, 'staff': u.is_staff, 'joined': not u.groups.filter(pk=office.pk).exists(), 'group': group})
    receipt.touch(mode=0o600)
    receipt.write_text(json.dumps(was, indent=2) + '\n', encoding='utf-8')
    with transaction.atomic():
        for u in _others():
            u.is_superuser = u.is_staff = False
            u.save(update_fields=['is_superuser', 'is_staff'])
            u.groups.add(office)
    return todo


@contextlib.contextmanager
def _restore():
    _restoring.append(1)
    try:
        yield
    finally:
        _restoring.pop()


def rollback(receipt_path):
    from django.contrib.auth.models import Group
    from django.db import transaction
    was = json.loads(Path(receipt_path).read_text(encoding='utf-8'))
    with transaction.atomic(), _restore():
        for pk, before in was.items():
            u = _users().filter(pk=int(pk), username=before['username']).first()
            if u is None:
                continue
            u.is_superuser, u.is_staff = True, before['staff']
            u.save(update_fields=['is_superuser', 'is_staff'])
            if before['joined']:
                u.groups.remove(*Group.objects.filter(name=before['group']))
    return 'rolled back'

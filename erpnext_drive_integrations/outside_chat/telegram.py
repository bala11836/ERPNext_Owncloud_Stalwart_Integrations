"""The bot's connection to Telegram (P178): the site's private settings and the few Bot API calls.

Every call to Telegram goes through `http` below, so a test stands in for that one function. Telegram puts the
bot's token in the address of every call; so no address, no answer text of Telegram's and no error of the HTTP
library is ever put into an error, a log line or an answer here: only our own fixed sentences and codes.

Site config (private, from the deployment profile, never in Git), under `cloud_outside_chat`:
`bot_token_file` or `bot_token`, `webhook_secret_file` or `webhook_secret`, and on a test site `test_recipients`
(the Telegram user ids the bot may write to and hear from; everyone else is ignored).
"""
import hmac
import re

import frappe

CONFIG_KEY = 'cloud_outside_chat'
API = 'https://api.telegram.org'
HEADER = 'X-Telegram-Bot-Api-Secret-Token'
TOKEN = re.compile(r'\d{5,20}:[A-Za-z0-9_-]{30,80}')
SECRET = re.compile(r'[A-Za-z0-9_-]{32,256}')   # Telegram allows 1 to 256 of these; we take no short one
TIMEOUT = 10
UPDATES = ['message', 'edited_message', 'callback_query']
BLOCKED, UNREACHABLE, FAILED, NOT_CONFIGURED, NOT_TEST_RECIPIENT = (
    'telegram_blocked', 'telegram_unreachable', 'telegram_failed', 'not_configured', 'not_test_recipient')
MESSAGES = {
    BLOCKED: 'The person has blocked the bot or has not started it.',
    UNREACHABLE: 'Telegram could not be reached.',
    FAILED: 'Telegram refused the call.',
    NOT_CONFIGURED: 'The bot is not set up on this site.',
    NOT_TEST_RECIPIENT: 'This site sends only to its enrolled test recipients.',
}
PERMANENT = (BLOCKED, NOT_TEST_RECIPIENT)   # trying again changes nothing


class TelegramError(Exception):
    """A failed call, as one of our own sentences and a code. It never carries the token, the address or
    Telegram's own text."""

    def __init__(self, code, status=None):
        super().__init__(MESSAGES[code])
        self.code, self.status = code, status


def _read(conf, key, pattern):
    """A private value given directly or as the path of a file that holds it; None when missing or not in the
    expected form. Nothing about the value is reported."""
    value = conf.get(key)
    path = conf.get(key + '_file')
    if not value and path:
        try:
            with open(path, encoding='utf-8') as handle:
                value = handle.read().strip()
        except (OSError, ValueError):
            return None
    return value if isinstance(value, str) and pattern.fullmatch(value) else None


def config():
    """The bot's private settings, or None when the token or the secret is missing or malformed."""
    conf = frappe.conf.get(CONFIG_KEY)
    if not isinstance(conf, dict):
        return None
    token, secret = _read(conf, 'bot_token', TOKEN), _read(conf, 'webhook_secret', SECRET)
    if not token or not secret:
        return None
    only = conf.get('test_recipients')
    recipients = None
    if only is not None:
        recipients = {int(v) for v in only if isinstance(v, int) and not isinstance(v, bool)} if isinstance(only, list) else set()
    return {'token': token, 'secret': secret, 'test_recipients': recipients}


def configured():
    return config() is not None


def secret_matches(given):
    """Whether the call carries the secret we gave Telegram for our address. Compared in constant time; without
    a configured secret nothing matches."""
    conf = config()
    if not conf or not isinstance(given, str) or not given:
        return False
    return hmac.compare_digest(given.encode('utf-8', 'replace'), conf['secret'].encode())


def may_reach(user_id):
    """On a test site only the enrolled test recipients are written to and heard."""
    conf = config()
    return bool(conf) and (conf['test_recipients'] is None or user_id in conf['test_recipients'])


def http(url, payload, timeout):
    """The one place a request leaves for Telegram: (HTTP status, the answer as a dict)."""
    import requests
    try:
        answer = requests.post(url, json=payload, timeout=timeout)
    except requests.RequestException:
        # The library's error text holds the address, and the address holds the token: it is dropped here.
        raise TelegramError(UNREACHABLE) from None
    try:
        data = answer.json()
    except ValueError:
        data = {}
    return answer.status_code, data if isinstance(data, dict) else {}


def call(method, payload):
    """One Bot API method; its `result`, or a TelegramError with our own code."""
    conf = config()
    if not conf:
        raise TelegramError(NOT_CONFIGURED)
    try:
        status, data = http(f'{API}/bot{conf["token"]}/{method}', payload, TIMEOUT)
    except TelegramError:
        raise
    except Exception:  # noqa: BLE001 - whatever it is, its text may hold the address with the token
        raise TelegramError(UNREACHABLE) from None
    if status == 200 and data.get('ok') is True:
        return data.get('result')
    if status == 403 or (status == 400 and 'chat not found' in str(data.get('description') or '').lower()):
        raise TelegramError(BLOCKED, status)
    if status >= 500 or status == 429:
        raise TelegramError(UNREACHABLE, status)
    raise TelegramError(FAILED, status)


def send_message(chat_id, text, markup=None):
    """Send one text; answers Telegram's id of the message."""
    if not may_reach(chat_id):
        raise TelegramError(NOT_TEST_RECIPIENT if configured() else NOT_CONFIGURED)
    payload = {'chat_id': chat_id, 'text': text, 'disable_web_page_preview': True}
    if markup:
        payload['reply_markup'] = markup
    result = call('sendMessage', payload)
    message_id = result.get('message_id') if isinstance(result, dict) else None
    if not isinstance(message_id, int):
        raise TelegramError(FAILED)
    return message_id


def answer_callback(callback_id):
    """Tell Telegram a menu button was handled (its wait mark stops). Never important enough to fail anything."""
    try:
        call('answerCallbackQuery', {'callback_query_id': callback_id})
    except TelegramError:
        pass


def set_webhook(url):
    """Give Telegram our address and our secret (the operator's one-time step, see the SOP). Only private
    messages, their edits and menu buttons are asked for."""
    conf = config()
    if not conf:
        raise TelegramError(NOT_CONFIGURED)
    call('setWebhook', {'url': url, 'secret_token': conf['secret'], 'allowed_updates': UPDATES,
                        'drop_pending_updates': False})
    return {'ok': True, 'updates': list(UPDATES)}

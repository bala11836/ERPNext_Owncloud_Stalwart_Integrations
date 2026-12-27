"""Which reads a text with template code may ask (owner, 27 December 2026; custom_hr/personal_templates.py puts the doors in place).

The rule is a short list, not a list of what is bad: a call passes when every argument is understood and allowed, and everything else
is refused. Three kinds of record types:

* **Closed** (`closed`): personal, or not on the list of open types. Nothing passes.
* **Partly closed** (`PEOPLE`): `Employee` and `User` by plain words that name an open field; `Bank Account` one record by its plain
  name, never a list, a count or a search.
* **Open**: fields, `link.field`, `[record type, field, operator, value]` and Frappe's function and child table forms, each checked
  where it leads.

The arguments are Frappe's own (`model/qb_query.py` execute, `database/database.py`, `database/query.py`, read in 16.63.1).
"""
import re

import frappe

from erpnext_drive_integrations.custom_hr import personal_rules as rules

PEOPLE = ('Employee', 'User', 'Bank Account')   # read without their personal part
_LIST = (('fields', 'filters', 'or_filters', 'group_by', 'order_by', 'limit', 'offset', 'limit_start', 'limit_page_length', 'as_list'),
         ('distinct', 'pluck', 'start', 'page_length', 'debug', 'ignore_permissions', 'ignore_ifnull', 'parent_doctype', 'run'))
_ONE = (('name',), ())
# Every function that takes a record type: its arguments after it by place, and those by name only.
SHAPES = {
    'get_doc': _ONE, 'get_cached_doc': _ONE, 'get_last_doc': (('filters', 'order_by'), ()), 'get_list': _LIST, 'get_all': _LIST,
    'get_value': (('filters', 'fieldname', 'ignore', 'as_dict', 'debug', 'order_by', 'cache'), ('pluck', 'distinct', 'run')),
    'exists': (('dn', 'cache'), ('debug',)), 'count': (('filters', 'debug', 'cache', 'distinct'), ()),
    'get_single_value': (('fieldname', 'cache'), ('debug', 'run'))}
_WORD = re.compile(r'\w+')
_ALIAS = re.compile(r'''(.+?)\s+as\s+[`"']?\w+[`"']?''', re.IGNORECASE | re.DOTALL)
_TABLE = re.compile(r'''[`"]?tab([\w\s-]+)[`"]?\.[`"]?(\w+)[`"]?''')
_LINK = re.compile(r'(\w+)\.(\w+)')
_TEXT = re.compile(r"'[^'\\]*'|\"[^\"\\]*\"")
_ORDER = re.compile(r'\s+(asc|desc)$', re.IGNORECASE)
# The arguments that name records or fields; every other one is a plain number or switch.
_NAMING = frozenset({'fields', 'fieldname', 'filters', 'or_filters', 'dn', 'name', 'group_by', 'order_by'})
_MANY = (list, tuple, set, frozenset)


def closed(doctype):
    """Whether nothing of this record type is read by a text: what is personal, and whatever is not on the list."""
    from erpnext_drive_integrations.custom_hr import personal_insights
    return not isinstance(doctype, str) or doctype not in PEOPLE and (
        rules.hidden_field(doctype, None) or doctype in rules.MONEY or doctype not in personal_insights.open_types() | rules.OPEN_TEXT)


def _given(call, args, kwargs):
    """The arguments by their names; None when one is not on the list."""
    places, by_name = SHAPES[call]
    if len(args) > len(places):
        return None
    given = dict(zip(places, args))
    for name, value in kwargs.items():
        if name in given or name not in places and name not in by_name:
            return None
        given[name] = value
    return given if all(name in _NAMING or _single(value) for name, value in given.items()) else None


def allowed(call, doctype, args=(), kwargs=None):
    """Whether this call, with these arguments, is one of the forms on the list."""
    given = None if closed(doctype) else _given(call, args, kwargs or {})
    if given is None:
        return False
    if call in ('get_doc', 'get_cached_doc'):   # a filter would tell what is hidden by whether something comes
        return isinstance(given.get('name'), (str, int, type(None)))
    filters = given.get('dn' if call == 'exists' else 'filters')
    if doctype == 'Bank Account' and not (call == 'get_value' and isinstance(filters, str) and filters.strip()):
        return False
    if call == 'get_single_value':
        return doctype not in PEOPLE and isinstance(given.get('fieldname'), str) and _field(doctype, given['fieldname'])
    fields, pluck = given.get('fieldname' if call == 'get_value' else 'fields'), None
    if call in ('get_list', 'get_all'):
        pluck = given.get('pluck')
        # Frappe takes fields and filters in either order.
        if isinstance(fields, dict) or fields and isinstance(fields, list) and isinstance(fields[0], list) \
                or fields and isinstance(filters, list) and len(filters) > 1 and isinstance(filters[0], str):
            fields, filters = filters, fields
    return _fields(doctype, fields) and _filter(doctype, filters) and _filter(doctype, given.get('or_filters')) \
        and (not pluck or isinstance(pluck, str) and _field(doctype, pluck)) \
        and _ordered(doctype, given.get('group_by')) and _ordered(doctype, given.get('order_by'))


# ---------- the parts ----------

def _single(value):
    """One plain value: no list, no dictionary, no piece of a query, no document."""
    return not isinstance(value, (dict, *_MANY)) and not hasattr(type(value), 'get_sql') and not hasattr(type(value), 'as_dict')


def _value(value):
    return _single(value) or isinstance(value, _MANY) and all(_single(each) for each in value)


def _own(doctype, field):
    """A field of this very record type."""
    if doctype in PEOPLE and not field.isascii():   # MariaDB takes the long s for an s
        return False
    if doctype == 'Employee' and rules.names_personal_field(field) or doctype in ('Employee', 'User') and rules.names_birth_date(field) \
            or doctype == 'User' and field.lower() in rules.SECRETS:
        return False
    return doctype == 'Bank Account' or not rules.hidden_field(doctype, field.lower())


def _there(target, field):
    """A field of another record type, reached from here. Bank accounts are not searched through a link either."""
    return not closed(target) and target != 'Bank Account' and _own(target, field)


def _leads_to(doctype, link):
    found = frappe.get_meta(doctype).get_field(link)
    return found.options if found else None


def _field(doctype, text):
    """One field: its plain name; for an open type also `link.field` and `tabX`.`field`."""
    text = text.strip()
    if _WORD.fullmatch(text):
        return _own(doctype, text)
    if doctype in PEOPLE:
        return False
    table = _TABLE.fullmatch(text)
    if table:
        return _own(doctype, table[2]) if table[1] == doctype else _there(table[1], table[2])
    link = _LINK.fullmatch(text)
    return bool(link) and _there(_leads_to(doctype, link[1]), link[2])


def _asked(doctype, text):
    """One field that is read: also with another name (`as`), or all of them."""
    text = text.strip()
    if text == '*':
        return doctype not in PEOPLE
    alias = _ALIAS.fullmatch(text)
    return _field(doctype, alias[1] if alias else text)


def _fields(doctype, fields):
    if fields is None:
        return True
    if isinstance(fields, str):
        return all(_asked(doctype, each) for each in fields.split(',') if each.strip())
    return isinstance(fields, (list, tuple)) and all(
        _fields(doctype, each) if isinstance(each, str) else isinstance(each, dict) and _made(doctype, each) for each in fields)


def _is_function(asked):
    return any(isinstance(each, str) and each.isupper() for each in asked)


def _made(doctype, asked):
    """`{'SUM': 'amount', 'as': 'total'}`, or `{'items': ['item_code']}` for the rows of a child table."""
    if doctype in PEOPLE or not all(isinstance(each, str) for each in asked):
        return False
    if _is_function(asked):
        return all(isinstance(value, str) and bool(_WORD.fullmatch(value)) if name.lower() == 'as' else name.isupper() and _inside(doctype, value)
                   for name, value in asked.items())
    for table, fields in asked.items():
        target = _leads_to(doctype, table)
        if closed(target) or target in PEOPLE or not isinstance(fields, (list, tuple)) or not _fields(target, fields):
            return False
    return True


def _inside(doctype, value):
    """What a function is given: a field, a text in quotes, a number, or another function."""
    if isinstance(value, (list, tuple)):
        return all(_inside(doctype, each) for each in value)
    if isinstance(value, dict):
        return _is_function(value) and _made(doctype, value)
    if isinstance(value, str):
        return value == '*' or bool(_TEXT.fullmatch(value)) or _field(doctype, value)
    return isinstance(value, (int, float, type(None)))


def _filter(doctype, asked):
    """A name; {field: value}; [field, operator, value]; [record type, field, operator, value]; or a list of these, with "and" and "or"."""
    if _single(asked):
        return True
    if isinstance(asked, dict):
        return all(isinstance(field, str) and _field(doctype, field) and (_value(value) or _compared(value)) for field, value in asked.items())
    if not isinstance(asked, (list, tuple)):
        return False
    if asked and isinstance(asked[0], str):
        return _condition(doctype, asked)
    return all(each.lower() in ('and', 'or') if isinstance(each, str) and index % 2 else isinstance(each, (list, tuple, dict)) and _filter(doctype, each)
               for index, each in enumerate(asked))


def _compared(value):
    """`['in', [...]]` as the value of a field."""
    return isinstance(value, (list, tuple)) and len(value) == 2 and isinstance(value[0], str) and _value(value[1])


def _condition(doctype, asked):
    if len(asked) in (4, 5):   # the fifth is an old switch
        target, field, compare, value = asked[:4]
        if not (isinstance(field, str) and isinstance(compare, str) and _value(value) and all(_single(each) for each in asked[4:])):
            return False
        if target == doctype:
            return _field(doctype, field)
        return target not in PEOPLE and bool(_WORD.fullmatch(field)) and _there(target, field)
    if len(asked) not in (2, 3) or len(asked) == 3 and not isinstance(asked[1], str):
        return False
    return _field(doctype, asked[0]) and _value(asked[-1])


def _ordered(doctype, text):
    """`a, b desc`"""
    return text is None or isinstance(text, str) and all(
        _field(doctype, _ORDER.sub('', each.strip())) for each in text.split(',') if each.strip())

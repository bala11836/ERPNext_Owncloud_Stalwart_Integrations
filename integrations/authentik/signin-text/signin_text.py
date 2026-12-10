"""The words on the sign-in screens and the browser tab's title (P206; owner, 10 December 2026).

The owner: "keep a single line as 'Log in to continue'"; "tomorrow we're not sure what will be hosted in the apps,
lets keep it generic". So a sign-in screen shows the logo and one line, "Log in to continue", and no app's name; the
passkey screens say "Set up your passkey" and "Replace your passkeys"; the browser tab carries the deployment's own
name (brand_name), never "authentik".

Run inside `ak shell` on an existing authentik. Load this file, then call one of:

    plan(profile)                  # what would change; changes nothing
    apply(profile, receipt_path)   # writes the before-state receipt first, then changes
    check(profile)                 # [] when the live state matches the profile
    rollback(receipt_path)         # puts back the titles the receipt holds and takes our style block out again

The profile (private: it holds the deployment's name; no secrets):

    {"brand_domain": "authentik-default", "brand_name": "<the deployment's name>",
     "flows": {"<slug of a flow a person sees>": "authentication" | "enrollment" | "recovery", ...},
     "texts": {"authentication": "Log in to continue"},      # optional: a different text per kind
     "hide_application_line": true}                          # optional, default true

What apply changes:
1. Each named flow's title (the heading of its screen) to the text of its kind (TEXTS, or the profile's "texts").
2. The brand's title (the browser tab) to brand_name.
3. The brand's style sheet: one marked block that hides authentik's own line "Log in to continue to <application>."
   on the identification screen (it names whichever app asked for the sign-in). authentik has no setting for that
   line, so it is hidden, not removed: the block is checked at every authentik upgrade (register entry AUTHENTIK-19).
   Only the lines between the markers are ever touched; the rest of the style sheet stays as it is.
A text can also be changed later in authentik's own admin screens (Flows, Brands); check() then reports the
difference, and apply puts the profile's text back.
"""
import json
import re
from pathlib import Path

TEXTS = {
    'authentication': 'Log in to continue',
    'enrollment': 'Set up your passkey',
    'recovery': 'Replace your passkeys',
}
BRAND_NAME = re.compile(r'^[A-Za-z0-9][A-Za-z0-9 ._()+-]{0,31}$')   # the same rule as the thin client's boot name
TEXT = re.compile(r'^[^<>{}\n]{1,80}$')
CSS_BEGIN = '/* signin-text: one line on the sign-in screen (P206); made by signin_text.py, do not edit */'
CSS_END = '/* /signin-text */'
# authentik 2026.8: the identification stage renders the application line as the first <p> of its form, and only
# when a sign-in was started by an application (renderPrelude). Nothing else on that screen is a <p> first child.
CSS_RULE = ':host(ak-stage-identification) form.pf-c-form > p:first-child { display: none !important; }'


def checked(profile):
    """The profile, with its defaults, or ValueError naming every problem."""
    problems = []
    p = dict(profile)
    if not isinstance(p.get('brand_domain'), str) or not p['brand_domain']:
        problems.append('brand_domain: the brand to change (its domain, such as authentik-default)')
    if not isinstance(p.get('brand_name'), str) or not BRAND_NAME.match(p['brand_name']):
        problems.append('brand_name: a letter or digit, then letters, digits, space, . _ ( ) + - (up to 32)')
    texts = dict(TEXTS)
    for kind, text in (p.get('texts') or {}).items():
        if kind not in TEXTS:
            problems.append(f'texts.{kind}: one of ' + ', '.join(TEXTS))
        elif not isinstance(text, str) or not TEXT.match(text):
            problems.append(f'texts.{kind}: 1 to 80 characters, no < > {{ }} or line break')
        else:
            texts[kind] = text
    flows = p.get('flows')
    if not isinstance(flows, dict) or not flows:
        problems.append('flows: at least one flow slug and its kind')
    else:
        for slug, kind in flows.items():
            if not isinstance(slug, str) or not re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,99}', slug):
                problems.append(f'flows: {slug!r} is not a flow slug')
            if kind not in TEXTS:
                problems.append(f'flows.{slug}: one of ' + ', '.join(TEXTS))
    hide = p.get('hide_application_line', True)
    if not isinstance(hide, bool):
        problems.append('hide_application_line: true or false')
    if problems:
        raise ValueError('; '.join(problems))
    p['texts'], p['hide_application_line'] = texts, hide
    return p


def css_with_block(css, hide):
    """The style sheet with our block (hide) or without it; everything outside the markers is kept as it is."""
    css = css or ''
    kept = re.sub(re.escape(CSS_BEGIN) + r'[\s\S]*?' + re.escape(CSS_END) + r'\n?', '', css)
    if not hide:
        return kept
    if kept and not kept.endswith('\n'):
        kept += '\n'
    return kept + CSS_BEGIN + '\n' + CSS_RULE + '\n' + CSS_END + '\n'


def wanted(profile):
    """What the profile asks for: {"brand": {...}, "flows": {slug: title}}."""
    p = checked(profile)
    return {'brand': {'domain': p['brand_domain'], 'title': p['brand_name'], 'hide': p['hide_application_line']},
            'flows': {slug: p['texts'][kind] for slug, kind in sorted(p['flows'].items())}}


def snapshot(profile):
    from authentik.brands.models import Brand
    from authentik.flows.models import Flow
    w = wanted(profile)
    brand = Brand.objects.filter(domain=w['brand']['domain']).first()
    flows = {slug: (Flow.objects.filter(slug=slug).values_list('title', flat=True).first()) for slug in w['flows']}
    return {'brand': None if brand is None else {'domain': brand.domain, 'title': brand.branding_title,
                                                 'css': brand.branding_custom_css or ''},
            'flows': flows}


def plan(profile):
    """The changes apply would make, as plain lines; [] when there is nothing to do."""
    w, s = wanted(profile), snapshot(profile)
    if s['brand'] is None:
        raise ValueError(f"no brand with the domain {w['brand']['domain']}")
    missing = [slug for slug, title in s['flows'].items() if title is None]
    if missing:
        raise ValueError('no flow with the slug ' + ', '.join(missing))
    out = []
    if s['brand']['title'] != w['brand']['title']:
        out.append(f"brand title: {s['brand']['title']!r} -> {w['brand']['title']!r}")
    if css_with_block(s['brand']['css'], w['brand']['hide']) != s['brand']['css']:
        out.append('brand style sheet: the application line ' + ('hidden' if w['brand']['hide'] else 'shown again'))
    for slug, title in w['flows'].items():
        if s['flows'][slug] != title:
            out.append(f'flow {slug}: {s["flows"][slug]!r} -> {title!r}')
    return out


def apply(profile, receipt_path):
    from django.db import transaction
    from authentik.brands.models import Brand
    from authentik.flows.models import Flow
    w = wanted(profile)
    todo = plan(profile)
    receipt = Path(receipt_path)
    if receipt.exists():
        before = json.loads(receipt.read_text(encoding='utf-8'))['before']   # a rerun keeps the original before-state
        if before['brand']['domain'] != w['brand']['domain'] or set(before['flows']) != set(w['flows']):
            raise RuntimeError('the receipt was written for a different profile')
    else:
        receipt.write_text(json.dumps({'before': snapshot(profile)}, indent=2) + '\n', encoding='utf-8')
        receipt.chmod(0o600)
    with transaction.atomic():
        brand = Brand.objects.select_for_update().get(domain=w['brand']['domain'])
        brand.branding_title = w['brand']['title']
        brand.branding_custom_css = css_with_block(brand.branding_custom_css, w['brand']['hide'])
        brand.save(update_fields=['branding_title', 'branding_custom_css'])
        for slug, title in w['flows'].items():
            flow = Flow.objects.select_for_update().get(slug=slug)
            if flow.title != title:
                flow.title = title
                flow.save(update_fields=['title'])   # save(), not update(): authentik clears its flow cache on save
    return todo


def check(profile):
    """[] when the live state matches the profile, else what differs."""
    return plan(profile)


def rollback(receipt_path):
    from django.db import transaction
    from authentik.brands.models import Brand
    from authentik.flows.models import Flow
    before = json.loads(Path(receipt_path).read_text(encoding='utf-8'))['before']
    with transaction.atomic():
        brand = Brand.objects.select_for_update().get(domain=before['brand']['domain'])
        brand.branding_title = before['brand']['title']
        # only our block goes (or comes back): a change made to the rest of the style sheet since then is kept
        brand.branding_custom_css = css_with_block(brand.branding_custom_css, CSS_BEGIN in before['brand']['css'])
        brand.save(update_fields=['branding_title', 'branding_custom_css'])
        for slug, title in before['flows'].items():
            flow = Flow.objects.select_for_update().filter(slug=slug).first()
            if title is not None and flow is not None and flow.title != title:
                flow.title = title
                flow.save(update_fields=['title'])
    return 'rolled back'

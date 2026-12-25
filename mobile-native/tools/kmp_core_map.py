"""Which files of `core` still name classes that exist only on the JVM (docs/kmp-core-map.md).

    python mobile-native/tools/kmp_core_map.py            the counts and what is left
    python mobile-native/tools/kmp_core_map.py --table    one Markdown row per file

Two measures: `java.`/`javax.` names (an import or a full name), and the names of Kotlin's own library that only its JVM
half has (`synchronized`, `String.format`, `Character`, ...). Comments and texts are not counted. `core/platform` is the
JVM side on purpose, so its files are counted apart. An `android.` name would be a fault: the exit code is then 1.
"""
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

CORE = Path(__file__).resolve().parents[1] / 'core/src/main/kotlin'
NAME = re.compile(r'(?<![\w.])(javax?|androidx?|org\.json|dalvik|sun)\.([a-z][\w]*(?:\.[a-z][\w]*)*)\.?([A-Z]\w*)?')
# Kotlin names that need no import on the JVM and do not exist in the shared library.
KOTLIN_JVM = {
    'synchronized': r'(?<![\w.])synchronized\(|@Synchronized\b',
    'ThreadLocal, Thread': r'\bThread(Local)?\b[.<(]',
    'Math': r'(?<![\w.])Math\.',
    'System': r'(?<![\w.])System(\.|::)',
    'Character, Integer': r'(?<![\w.])(Character|Integer)\.',
    'format': r'(?<![\w.])String\.format\(|(?<=")\.format\(',
    'Charsets, String(bytes)': r'\bCharsets\.|(?<![\w.])String\([a-zA-Z]',
    'toByteArray()': r'\.toByteArray\(\)(?!\s*\}\.)',
    'toSortedMap': r'\.toSortedMap\(',
    'codePoints': r'\.codePoint(s|At|Before|Count)\(|\.offsetByCodePoints\(|\.appendCodePoint\(|\.isHighSurrogate\(',
    'javaClass': r'\.javaClass\b|::class\.java\b',
    'decimal helpers': r'\.toBig(Decimal|Integer)(OrNull)?\(',
    'collections of the JVM': r'\bremoveIf\b|\bputIfAbsent\b|\bcomputeIfAbsent\b|\bconcurrentMap\b|\.sortedMapOf\(',
}


def code_of(text: str) -> str:
    """The text without comments, and with every text literal emptied (its `${}` parts kept)."""
    out, i, n = [], 0, len(text)
    stack = []  # open `${` braces: how deep the braces are inside each
    while i < n:
        if stack and text[i] == '}' and stack[-1] == 0:
            stack.pop()
            out.append(' ')
            i = _text(text, i + 1, out, stack)
            continue
        if text.startswith('/*', i):
            depth, i = 1, i + 2
            while i < n and depth:
                if text.startswith('/*', i):
                    depth, i = depth + 1, i + 2
                elif text.startswith('*/', i):
                    depth, i = depth - 1, i + 2
                else:
                    out.append('\n' if text[i] == '\n' else '')
                    i += 1
            continue
        if text.startswith('//', i):
            i = text.find('\n', i)
            i = n if i < 0 else i
            continue
        if text.startswith('"""', i):
            end = text.index('"""', i + 3)
            while text[end:end + 4] == '""""':
                end += 1
            out.append('""')
            i = end + 3
            continue
        if text[i] == '"':
            out.append('"')
            i = _text(text, i + 1, out, stack)
            continue
        if text[i] == "'":
            end = text.index("'", i + 2 if text[i + 1] != '\\' else i + 3)
            out.append("' '")
            i = end + 1
            continue
        if stack:
            stack[-1] += {'{': 1, '}': -1}.get(text[i], 0)
        out.append(text[i])
        i += 1
    return ''.join(out)


def _text(text, i, out, stack):
    """Reads on inside a text; stops after its end or at the start of a `${` part."""
    while text[i] != '"':
        if text[i] == '\\':
            i += 2
        elif text.startswith('${', i):
            stack.append(0)
            out.append(' ')
            return i + 2
        else:
            i += 1
    out.append('"')
    return i + 1


def scan():
    rows = {}
    for path in sorted(CORE.rglob('*.kt')):
        code = code_of(path.read_text(encoding='utf-8'))
        families, kotlin = defaultdict(set), []
        for m in NAME.finditer(code):
            root = m[1] + '.' + m[2].split('.')[0]
            families['java.util' if root == 'java.util' else root].add(m[3] or m[2])
        for name, rule in KOTLIN_JVM.items():
            if re.search(rule, code):
                kotlin.append(name)
        rows[path] = (families, kotlin)
    return rows


def main() -> int:
    rows = scan()
    seam = {p for p in rows if 'platform' in p.relative_to(CORE).parts}
    rules = [p for p in rows if p not in seam]
    if '--table' in sys.argv:
        print('| File | `java.*` names | Kotlin names of the JVM only |\n|:--|:--|:--|')
        for p in rules:
            families, kotlin = rows[p]
            if families or kotlin:
                print(f"| `{p.name}` | " + '; '.join(f"`{f}`: {', '.join(sorted(v))}" for f, v in sorted(families.items())) + f" | {', '.join(kotlin)} |")
    per = Counter(f for p in rules for f in rows[p][0])
    java_free = [p for p in rules if not rows[p][0]]
    both_free = [p for p in java_free if not rows[p][1]]
    print(f'{len(rules)} rule files, {len(seam)} platform files')
    print(f'no java.* or javax.* name: {len(java_free)} of {len(rules)} ({100 * len(java_free) / len(rules):.0f} %)')
    print(f'and no Kotlin name of the JVM only: {len(both_free)} of {len(rules)} ({100 * len(both_free) / len(rules):.0f} %)')
    print('files per family: ' + ', '.join(f'{f} {n}' for f, n in per.most_common()))
    print('files per Kotlin name: ' + ', '.join(f'{f} {n}' for f, n in Counter(k for p in rules for k in rows[p][1]).most_common()))
    for p in rules:
        if rows[p][0]:
            print(f"left: {p.name}: {', '.join(sorted(f + ' ' + ' '.join(sorted(v)) for f, v in rows[p][0].items()))}")
    android = [p.name for p in rows for f in rows[p][0] if f.startswith(('android', 'dalvik', 'org.json', 'sun'))]
    print(f'android.* names: {len(android)} {android or ""}')
    return 1 if android else 0


if __name__ == '__main__':
    sys.exit(main())

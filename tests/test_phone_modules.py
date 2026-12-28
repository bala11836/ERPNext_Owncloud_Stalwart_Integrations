"""Neither phone app uses anything of the other; the shared rules use neither (proposed, docs/decisions.md)."""
import json
import re
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# What the code and the build files of each folder may not name. A README may.
FORBIDDEN = {
    'mobile-native': r'ios-app|ErpShell|shared-rules/iphone|platform\.(darwin|Foundation|UIKit|CoreCrypto)\b',
    'ios-app': r'mobile-native|\bandroidx?\.|com\.example\.erp\.(?!ios\b|core\b)\w',
    'shared-rules': r'mobile-native|ios-app|ErpShell|project\(',
}
# Names the shared rules may not use, imported or written in full; a text that only holds such a name (a reason of Android's) may.
NOT_SHARED = r'(?<![\w.])(?:(?:androidx?|dalvik|org\s*\.\s*json)\s*\.|com\.example\.erp\.(?!core\b)\w)'
# Java's names stand only in Android's half (what the iPhone's build leaves out) and in tests.
JAVA = r'(?<![\w.])javax?\s*\.\s*\w'
ANDROIDS = {'com/example/erp/core/platform/**', 'com/example/erp/core/hybrid/**', 'com/example/erp/core/Seal.kt'}
CODE = {'.kt', '.kts', '.java', '.swift', '.m', '.h', '.pbxproj', '.plist', '.xcconfig', '.entitlements', '.properties', '.xml', '.pro', '.sh', '.toml'}


BLOCKS = {'.kt', '.kts', '.java', '.swift', '.m', '.h', '.pbxproj', '.xcconfig'}  # the kinds with `//` and `/*`
HASHED = {'.properties', '.toml', '.sh', '.pro'}  # the kinds with `#`; any other kind (XML) is read whole


def read(text, kind='.kt'):
    """(the code without its comments, the same without the words of its texts). Comments may name the other app. What looks like
    a comment inside a text ("a/**", a web address) is not one, and code inside a text ("${x.y}") is code."""
    if kind in HASHED:
        text = re.sub(r'^\s*#[^\n]*', '', text, flags=re.M)
    if kind not in BLOCKS:
        return text, text
    opens, closes, hole = ('(', ')', '\\(') if kind == '.swift' else ('{', '}', '${')
    in_code = re.compile(r"""/\*|//|\"{3}|"|'(?:\\.[^'\n]*|[^'\\\n])'|[%s%s]""" % (opens, closes))
    in_text = {'"': re.compile(re.escape(hole) + r'|\\.|"|\n', re.S), '"""': re.compile(re.escape(hole) + r'|"{3,}')}
    code, bare, inside, at = [], [], [], 0  # inside: the open quotes, and for each hole in a text how many brackets are open
    while True:
        quote = inside[-1] if inside and isinstance(inside[-1], str) else None
        hit = (in_text[quote] if quote else in_code).search(text, at)
        code.append(text[at:hit.start() if hit else None])
        bare.append('' if quote else code[-1])
        if not hit:
            break
        token, at = hit[0], hit.end()
        if token in ('/*', '//'):
            depth = 1
            if token == '//':
                at = (text + '\n').index('\n', at)
            while token == '/*' and depth:
                edge = re.compile(r'/\*|\*/').search(text, at)
                if not edge:
                    raise ValueError('a comment without an end')
                at = edge.end()
                depth += -1 if edge[0] == '*/' else kind in ('.kt', '.kts', '.swift')  # only these count a comment in a comment
            code.append(' ')
            bare.append(' ')
            continue
        code.append(token)
        bare.append(token)
        if quote:
            if token == hole:
                inside.append(0)
            elif token.startswith(quote):
                inside.pop()
            elif token == '\n':
                raise ValueError('a text without an end')
        elif token in ('"', '"""'):
            inside.append(token)
        elif inside and token == opens:
            inside[-1] += 1
        elif inside and token == closes:
            inside[-1] -= 1
            if inside[-1] < 0:
                inside.pop()
    if inside:
        raise ValueError('a text without an end')
    return ''.join(code), ''.join(bare)


def wrong_in(folder, text, kind='.kt', java=True):
    """[java]: whether this file may use Java's names (only asked for the shared rules)."""
    code, bare = read(text, kind)
    return (re.search(FORBIDDEN[folder], code)
            or folder == 'shared-rules' and (re.search(NOT_SHARED, bare) or not java and re.search(JAVA, bare)) or None)


def java_may_stand_in(path):
    """[path] inside shared-rules. The rules both phones build and the iPhone's half do without Java."""
    if path.startswith('src/main/kotlin/'):
        name = path.removeprefix('src/main/kotlin/')
        return any(name == a or a.endswith('/**') and name.startswith(a[:-2]) for a in ANDROIDS)
    return not re.match(r'iphone/src/(?!jvm)\w*Main/', path)


def libraries(build):
    """Every `plugins` and `dependencies` block of a build file, and every other word that could bring in code."""
    code, bare = read(build, '.kts')
    blocks = {name: ' '.join(body.split()) for name, body in re.findall(r'([\w.]*(?:plugins|dependencies))\s*\{([^{}]*)\}', code)}
    return blocks, sorted(re.findall(r'\b(?:plugins?|dependencies|apply|buildscript|configurations|libs|files|fileTree|cinterops|cocoapods|swiftPMDependencies|srcDirs?)\b', bare))


def code_files(folder):
    listed = subprocess.run(['git', 'ls-files', '--cached', '--others', '--exclude-standard', folder],
                            cwd=ROOT, capture_output=True, text=True, check=True).stdout.splitlines()
    return [ROOT / f for f in listed if Path(f).suffix in CODE and (ROOT / f).is_file()]


class PhoneModulesTests(unittest.TestCase):
    def test_no_phone_app_names_the_other(self):
        for folder in FORBIDDEN:
            files = code_files(folder)
            self.assertTrue(files, folder)
            found = {f.relative_to(ROOT).as_posix(): hit[0] for f in files if (hit := wrong_in(
                folder, f.read_text(encoding='utf-8'), f.suffix, folder != 'shared-rules' or java_may_stand_in(f.relative_to(ROOT / folder).as_posix())))}
            self.assertEqual(found, {}, folder)

    def test_no_link_leads_out_of_a_folder(self):
        for folder in FORBIDDEN:
            for f in code_files(folder):
                self.assertTrue(f.resolve().is_relative_to((ROOT / folder).resolve()), f)

    def test_the_android_build_reads_its_own_folder_and_the_shared_rules_only(self):
        settings = read((ROOT / 'mobile-native/settings.gradle.kts').read_text(encoding='utf-8'), '.kts')[0]
        self.assertEqual(re.findall(r'include\w*\(([^)]*)\)', settings), ['":core", ":app"'])
        self.assertEqual(re.findall(r'file\("([^"]*)"\)', settings), ['../shared-rules'])
        self.assertEqual(subprocess.run(['git', 'ls-files', 'mobile-native/core'], cwd=ROOT, capture_output=True, text=True, check=True).stdout, '')  # nothing builds or tests that folder

    def test_the_module_list_says_the_same(self):
        depends = {m['id']: m['depends_on'] for m in json.loads((ROOT / 'modules.json').read_text(encoding='utf-8'))['modules']}
        self.assertEqual({k: depends[k] for k in FORBIDDEN},
                         {'mobile-native': ['shared-rules'], 'ios-app': ['shared-rules'], 'shared-rules': []})

    def test_the_iphone_leaves_out_only_what_is_androids(self):
        """A rule or a test that is quietly left out of the iPhone's build would look like a pass."""
        build = (ROOT / 'shared-rules/iphone/build.gradle.kts').read_text(encoding='utf-8')
        main, test = (set(re.findall(r'"((?:com/|\*\*/)[^"]+)"', part)) for part in build.split('nativeTest {'))
        self.assertEqual(main, ANDROIDS)
        self.assertEqual(test, {
            '**/*JvmTest.kt', 'com/example/erp/core/hybrid/**', 'com/example/erp/core/SealTest.kt',
            'com/example/erp/core/AndroidJavaTest.kt', 'com/example/erp/core/CrashReportTest.kt'})

    def test_a_new_library_needs_a_new_line_here(self):
        """The rules' README says that they need nothing but Kotlin's own library: a library is looked at before it comes in."""
        android = (ROOT / 'shared-rules/build.gradle.kts').read_text(encoding='utf-8')
        iphone = (ROOT / 'shared-rules/iphone/build.gradle.kts').read_text(encoding='utf-8')
        self.assertEqual(libraries(android), (
            {'plugins': 'id("org.jetbrains.kotlin.jvm")', 'dependencies': 'testImplementation("junit:junit:4.13.2")'}, ['dependencies', 'plugins']))
        self.assertEqual(libraries(iphone), (
            {'plugins': 'kotlin("multiplatform") version "2.2.10"', 'jvmTest.dependencies': 'implementation("junit:junit:4.13.2")'},
            ['dependencies', 'plugins', 'srcDir', 'srcDir']))
        for build, before, more in ((android, 'dependencies {', '\n    implementation("a:b:1")'), (iphone, 'jvmTest.dependencies {', ' implementation("a:b:1");'),
                                    (iphone, 'sourceSets {', '\n        commonMain.dependencies { implementation("a:b:1") }'),
                                    (iphone, 'plugins {', '\n    kotlin("plugin.serialization") version "2.2.10"'),
                                    (android, 'kotlin {', '\n    project.dependencies.add("implementation", "a:b:1")')):
            self.assertIn(before, build)
            self.assertNotEqual(libraries(build.replace(before, before + more)), libraries(build), more)

    def test_the_check_sees_a_use(self):
        for folder, line in (('mobile-native', 'val x = file("../ios-app/x")'), ('ios-app', 'import com.example.erp.face.FaceLab'),
                             ('ios-app', 'path = "../mobile-native/app"'), ('shared-rules', 'import android.content.Context'),
                             ('shared-rules', 'implementation(project(":app"))'), ('shared-rules', 'import com.example.erp.face.FaceLab'),
                             ('shared-rules', 'val now = android.os.SystemClock.elapsedRealtime()'), ('shared-rules', 'fun f(x: androidx.core.util.Pair<A, B>)'),
                             ('shared-rules', 'val o = org.json.JSONObject()'), ('shared-rules', 'com.example.erp.face.FaceLab.run()'),
                             ('shared-rules', 'val s = "now ${android.os.Build.MODEL}"'),
                             # After a text that looks like the start of a comment, and before one that looks like its end.
                             ('mobile-native', 'exclude("a/**")\nval x = file("../ios-app/x")\nexclude("**/b")'),
                             ('shared-rules', 'val a = "image/*"\nimport android.net.Uri\nval b = "*/*"'),
                             ('shared-rules', 'val a = """x "/* y"""\nval b = android.net.Uri.EMPTY // */'),
                             ('shared-rules', "val q = '\"'\nval a = \"/*\"\nval b = android.net.Uri.EMPTY\nval c = \"*/\""),
                             ('shared-rules', 'val a = "${m["/*"]}"\nval b = android.net.Uri.EMPTY\nval c = "*/"')):
            self.assertTrue(wrong_in(folder, line), line)
        for folder, line in (('ios-app', 'bundle = com.example.erp.ios;'), ('ios-app', 'import com.example.erp.core.Money'),
                             ('shared-rules', '// as in mobile-native'), ('shared-rules', 'package com.example.erp.core'),
                             ('shared-rules', '/* as /* in */ mobile-native */ val x = 1'), ('shared-rules', 'val web = "https://a.example/*" // mobile-native'),
                             ('shared-rules', 'const val ANR = "android.app.ApplicationExitInfo.REASON_ANR"')):
            self.assertFalse(wrong_in(folder, line), line)
        # In another kind of file a comment looks different.
        self.assertTrue(wrong_in('mobile-native', '#import "../ios-app/x.h"', '.h'))
        self.assertTrue(wrong_in('ios-app', 'let a = "\\(f("/*"))"\nlet b = "../mobile-native"\nlet c = "*/"', '.swift'))
        self.assertTrue(wrong_in('mobile-native', '-keep class a.** { *; }\n-include ../ios-app/x.pro', '.pro'))
        self.assertFalse(wrong_in('mobile-native', '# as in ios-app', '.properties'))
        for open_end in ('/* no end', 'val a = "no end'):
            self.assertRaises(ValueError, wrong_in, 'shared-rules', open_end)

    def test_the_check_sees_java_in_the_common_rules(self):
        for line in ('import java.time.LocalDate', 'val now = java.time.Instant.now()', 'val c: javax.crypto.Cipher? = null', 'val s = "${java.util.UUID.randomUUID()}"'):
            self.assertTrue(wrong_in('shared-rules', line, java=False), line)
            self.assertFalse(wrong_in('shared-rules', line), line)
        for line in ('val name = X::class.java.name', 'val t = "java.time"', '// java.time'):
            self.assertFalse(wrong_in('shared-rules', line, java=False), line)
        for path, may in (('src/main/kotlin/com/example/erp/core/Money.kt', False), ('src/main/kotlin/com/example/erp/core/platform/Time.kt', True),
                          ('src/main/kotlin/com/example/erp/core/Seal.kt', True), ('src/main/kotlin/com/example/erp/core/hybrid/Hybrid.kt', True),
                          ('src/main/kotlin/com/example/erp/core/Sealed.kt', False), ('src/test/kotlin/com/example/erp/core/MoneyTest.kt', True),
                          ('iphone/src/commonMain/kotlin/platform/Time.kt', False), ('iphone/src/iosMain/kotlin/Os.kt', False),
                          ('iphone/src/jvmMain/kotlin/Os.kt', True), ('iphone/src/nativeTest/kotlin/java/Time.kt', True)):
            self.assertEqual(java_may_stand_in(path), may, path)
        rules = [f.relative_to(ROOT / 'shared-rules').as_posix() for f in code_files('shared-rules') if f.suffix == '.kt']
        self.assertGreater(sum(not java_may_stand_in(f) for f in rules), 50)


if __name__ == '__main__':
    unittest.main()

"""Neither phone app uses anything of the other; the shared rules use neither (owner, 26 December 2026)."""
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
    'shared-rules': r'mobile-native|ios-app|ErpShell|(?m:^import (androidx?\.|dalvik\.|org\.json\.|com\.example\.erp\.(?!core\b)))|project\(',
}
CODE = {'.kt', '.kts', '.java', '.swift', '.m', '.h', '.pbxproj', '.plist', '.xcconfig', '.entitlements', '.properties', '.xml', '.pro', '.sh', '.toml'}


def without_comments(text):
    """Comments may name the other app; a `//` inside a text (a web address) is left alone."""
    return re.sub(r'/\*.*?\*/|(?<!:)//[^\n]*|^\s*#[^\n]*', '', text, flags=re.S | re.M)


def wrong_in(folder, text):
    return re.search(FORBIDDEN[folder], without_comments(text))


def code_files(folder):
    listed = subprocess.run(['git', 'ls-files', '--cached', '--others', '--exclude-standard', folder],
                            cwd=ROOT, capture_output=True, text=True, check=True).stdout.splitlines()
    return [ROOT / f for f in listed if Path(f).suffix in CODE and (ROOT / f).is_file()]


class PhoneModulesTests(unittest.TestCase):
    def test_no_phone_app_names_the_other(self):
        for folder in FORBIDDEN:
            files = code_files(folder)
            self.assertTrue(files, folder)
            found = {f.relative_to(ROOT).as_posix(): hit[0] for f in files if (hit := wrong_in(folder, f.read_text(encoding='utf-8')))}
            self.assertEqual(found, {}, folder)

    def test_no_link_leads_out_of_a_folder(self):
        for folder in FORBIDDEN:
            for f in code_files(folder):
                self.assertTrue(f.resolve().is_relative_to((ROOT / folder).resolve()), f)

    def test_the_android_build_reads_its_own_folder_and_the_shared_rules_only(self):
        settings = without_comments((ROOT / 'mobile-native/settings.gradle.kts').read_text(encoding='utf-8'))
        self.assertEqual(re.findall(r'include\w*\(([^)]*)\)', settings), ['":core", ":app"'])
        self.assertEqual(re.findall(r'file\("([^"]*)"\)', settings), ['../shared-rules'])

    def test_the_module_list_says_the_same(self):
        depends = {m['id']: m['depends_on'] for m in json.loads((ROOT / 'modules.json').read_text(encoding='utf-8'))['modules']}
        self.assertEqual({k: depends[k] for k in FORBIDDEN},
                         {'mobile-native': ['shared-rules'], 'ios-app': ['shared-rules'], 'shared-rules': []})

    def test_the_iphone_leaves_out_only_what_is_androids(self):
        """A rule or a test that is quietly left out of the iPhone's build would look like a pass."""
        build = (ROOT / 'shared-rules/iphone/build.gradle.kts').read_text(encoding='utf-8')
        self.assertEqual(set(re.findall(r'"((?:com/|\*\*/)[^"]+)"', build)), {
            'com/example/erp/core/platform/**', 'com/example/erp/core/hybrid/**', 'com/example/erp/core/Seal.kt',
            '**/*JvmTest.kt', 'com/example/erp/core/SealTest.kt', 'com/example/erp/core/AndroidJavaTest.kt', 'com/example/erp/core/CrashReportTest.kt'})

    def test_the_check_sees_a_use(self):
        for folder, line in (('mobile-native', 'val x = file("../ios-app/x")'), ('ios-app', 'import com.example.erp.face.FaceLab'),
                             ('ios-app', 'path = "../mobile-native/app"'), ('shared-rules', 'import android.content.Context'),
                             ('shared-rules', 'implementation(project(":app"))'), ('shared-rules', 'import com.example.erp.face.FaceLab')):
            self.assertTrue(wrong_in(folder, line), line)
        for folder, line in (('ios-app', 'bundle = com.example.erp.ios;'), ('ios-app', 'import com.example.erp.core.Money'),
                             ('shared-rules', '// as in mobile-native'), ('shared-rules', 'package com.example.erp.core')):
            self.assertFalse(wrong_in(folder, line), line)


if __name__ == '__main__':
    unittest.main()

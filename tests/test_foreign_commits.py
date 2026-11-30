"""P123: another author's work reaches main only with its own acceptance."""
import pathlib
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import check_foreign_commits as check  # noqa: E402

OURS = {'ours@users.noreply.github.com'}


def row(sha, mail, name='Someone', subject='a change'):
    return {'sha': sha, 'mail': mail, 'name': name, 'subject': subject}


class Rules(unittest.TestCase):
    def test_our_own_commits_pass_and_another_authors_do_not(self):
        rows = [row('a' * 40, 'ours@users.noreply.github.com'), row('b' * 40, 'colleague@users.noreply.github.com')]
        bad, good = check.outside(rows, OURS)
        self.assertEqual([r['sha'] for r in bad], ['b' * 40])
        self.assertEqual(good, [])

    def test_a_named_commit_is_accepted_and_others_stay_refused(self):
        text = 'Notes\nAccepted outside work: bbbbbbb, ccccccc (owner, 29 November 2026)\n'
        ids, everything = check.accepted([text])
        self.assertEqual((ids, everything), ({'bbbbbbb', 'ccccccc'}, False))
        rows = [row('b' * 40, 'x@example.net'), row('d' * 40, 'y@example.net')]
        bad, good = check.outside(rows, OURS, ids, everything)
        self.assertEqual(([r['sha'][0] for r in bad], [r['sha'][0] for r in good]), (['d'], ['b']))

    def test_all_accepts_every_outside_commit_but_only_with_who_and_when(self):
        self.assertEqual(check.accepted(['Accepted outside work: all (owner, 29 November 2026)']), (set(), True))
        self.assertEqual(check.accepted(['Accepted outside work: all']), (set(), False), 'who and when are required')

    def test_the_list_holds_no_personal_address(self):
        for address in check.our_authors():
            self.assertTrue(address.endswith('@users.noreply.github.com'), address)


class OnARealBranch(unittest.TestCase):
    def test_a_branch_built_on_someone_elses_commit_fails_until_it_is_named(self):
        with tempfile.TemporaryDirectory() as d:
            def git(*args, mail='ours@users.noreply.github.com'):
                env = {'GIT_AUTHOR_NAME': 'A', 'GIT_AUTHOR_EMAIL': mail, 'GIT_COMMITTER_NAME': 'A',
                       'GIT_COMMITTER_EMAIL': mail, 'PATH': __import__('os').environ['PATH'],
                       'HOME': d, 'GIT_CONFIG_NOSYSTEM': '1'}
                return subprocess.run(['git', *args], cwd=d, env=env, capture_output=True, text=True,
                                      check=True).stdout.strip()
            git('init', '-q', '-b', 'main')
            git('commit', '-q', '--allow-empty', '-m', 'base')
            git('checkout', '-q', '-b', 'feature')
            git('commit', '-q', '--allow-empty', '-m', 'their work', mail='colleague@users.noreply.github.com')
            theirs = git('rev-parse', 'HEAD')
            git('commit', '-q', '--allow-empty', '-m', 'our work on top')
            rows = check.commits('main', 'feature', cwd=d)
            bad, _ = check.outside(rows, OURS)
            self.assertEqual([r['sha'] for r in bad], [theirs])
            bad, good = check.outside(rows, OURS, *check.accepted([f'Accepted outside work: {theirs[:9]} (owner, today)']))
            self.assertEqual((bad, [r['sha'] for r in good]), ([], [theirs]))


if __name__ == '__main__':
    unittest.main()

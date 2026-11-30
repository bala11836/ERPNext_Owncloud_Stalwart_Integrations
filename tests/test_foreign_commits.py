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

    def test_the_maintainers_are_logins_not_addresses(self):
        names = check.maintainers()
        self.assertTrue(names)
        for name in names:
            self.assertRegex(name, r'^[a-z0-9-]+$', name)


LINE = 'Accepted outside work: bbbbbbb (owner, 30 November 2026)'


def fake_github(pr_author, body='', comments=(), reviews=()):
    def get(url):
        if url.endswith('/pulls/7'):
            return {'user': {'login': pr_author}, 'body': body}
        if '/issues/7/comments' in url:
            return [{'user': {'login': who}, 'body': text} for who, text in comments]
        if '/pulls/7/reviews' in url:
            return [{'user': {'login': who}, 'body': text} for who, text in reviews]
        raise AssertionError(url)
    return get


class OnlyAMaintainersLineCounts(unittest.TestCase):
    def texts(self, *args, **kwargs):
        return check.github_texts('o/r', 7, get=fake_github(*args, **kwargs), trusted={'Maint'})

    def test_a_contributor_cannot_accept_their_own_work_in_the_description(self):
        self.assertEqual(check.accepted(self.texts('contributor', body=LINE)), (set(), False))

    def test_nor_in_their_own_comment_or_review(self):
        texts = self.texts('contributor', comments=[('contributor', LINE)], reviews=[('contributor', LINE)])
        self.assertEqual(check.accepted(texts), (set(), False))

    def test_a_maintainers_comment_or_review_counts(self):
        self.assertEqual(check.accepted(self.texts('contributor', comments=[('maint', LINE)]))[0], {'bbbbbbb'})
        self.assertEqual(check.accepted(self.texts('contributor', reviews=[('MAINT', LINE)]))[0], {'bbbbbbb'})

    def test_the_description_counts_when_a_maintainer_opened_the_pull_request(self):
        self.assertEqual(check.accepted(self.texts('maint', body=LINE))[0], {'bbbbbbb'})

    def test_missing_bodies_and_users_do_not_break_it(self):
        texts = check.github_texts('o/r', 7, trusted={'maint'}, get=lambda url: (
            {'user': None, 'body': None} if url.endswith('/pulls/7') else [{'user': None, 'body': None},
                                                                          {'user': {'login': 'maint'}, 'body': None}]))
        self.assertEqual(check.accepted(texts), (set(), False))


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

    def test_githubs_temporary_merge_commit_is_not_counted_when_the_head_is_given(self):
        # A pull request check runs on a merge commit GitHub makes for each run, attributed to the contributor and
        # with a new id every time; checking the pull request's head leaves it out.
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
            git('checkout', '-q', 'main')
            git('commit', '-q', '--allow-empty', '-m', 'ours on main meanwhile')
            git('checkout', '-q', '--detach')
            git('merge', '-q', '--no-ff', '-m', 'Merge into main', 'feature', mail='colleague@users.noreply.github.com')
            rows = check.commits('main', 'HEAD', cwd=d)
            self.assertEqual(len(check.outside(rows, OURS)[0]), 2, 'the merge commit is counted on HEAD')
            accepted = check.accepted([f'Accepted outside work: {theirs[:9]} (owner, today)'])
            self.assertEqual(check.outside(check.commits('main', theirs, cwd=d), OURS, *accepted)[0], [])


if __name__ == '__main__':
    unittest.main()

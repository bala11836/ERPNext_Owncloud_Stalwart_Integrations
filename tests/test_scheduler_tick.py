"""Frappe wakes its scheduler every 240 seconds unless the bench says otherwise, so a job "every minute" ran every four.
Our stack must say 60, and before the scheduler starts, because Frappe reads it once."""
import ast
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / 'erpnext_drive_integrations'
STACK = json.loads((ROOT / 'deployment/stacks/erp.compose.json').read_text(encoding='utf-8'))['services']


def tick():
    command = STACK['configurator']['command'][0]
    found = re.findall(r'&& bench set-config -gp scheduler_tick_interval (\d+)(?= &&|$)', command)
    return [int(each) for each in found]


class SchedulerTick(unittest.TestCase):
    def test_the_stack_wakes_the_scheduler_every_minute(self):
        self.assertEqual(tick(), [60])

    def test_the_scheduler_starts_only_after_it_is_written(self):
        self.assertEqual(STACK['scheduler']['depends_on']['configurator']['condition'], 'service_completed_successfully')

    def test_we_do_have_jobs_for_every_minute(self):
        """Without one the setting would have no reason: then take it back."""
        self.assertTrue([f for f in APP.rglob('*hooks.py') if '"* * * * *"' in f.read_text(encoding='utf-8')])

    def test_the_watch_outside_does_not_take_the_ordinary_wait_for_a_standstill(self):
        """With 240 seconds the push sweep was "stopped" for the watch (3 minutes) in every round."""
        tree = ast.parse((APP / 'mobile_push/alert_watch.py').read_text(encoding='utf-8'))
        beat = next(n.value.value for n in tree.body if isinstance(n, ast.Assign) and n.targets[0].id == 'BEAT_MINUTES')
        self.assertGreaterEqual(beat * 60, 3 * tick()[0])


if __name__ == '__main__':
    unittest.main()

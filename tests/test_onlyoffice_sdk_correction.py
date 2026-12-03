"""P61, register OFFICE-8: the one-statement correction of ONLYOFFICE's date-filter fault."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'integrations/onlyoffice'))
import patch_sdkjs  # noqa: E402

FAULT = 'a();for(;;){var cc=new ya;this.dda.push(cc.Eh(L))}b()'


class Correction(unittest.TestCase):
    def test_the_element_is_read_then_stored(self):
        new, state = patch_sdkjs.corrected(FAULT)
        self.assertEqual(state, 'patched')
        self.assertEqual(new, 'a();for(;;){var cc=new ya;cc.Eh(L);this.dda.push(cc)}b()')
        self.assertEqual(patch_sdkjs.corrected(new), (new, 'already'))

    def test_an_unknown_build_is_left_alone(self):
        for text in ('nothing here', FAULT + FAULT):
            self.assertEqual(patch_sdkjs.corrected(text), (text, 'unknown'))


if __name__ == '__main__':
    unittest.main()

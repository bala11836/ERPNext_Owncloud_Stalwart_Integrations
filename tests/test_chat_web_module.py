"""Our module inside the chat screen (P73, P111, P53; register CHAT-5): read as text, as the browser gets it.

The module runs only inside Element Web, so these checks are static: what it hides, what it answers the Desk, that
it answers only the Desk, and that a new Element image cannot be pinned without checking the module against it.
"""
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULE = (ROOT / 'integrations/chat/web-module/index.js').read_text(encoding='utf-8')
BASE = json.loads((ROOT / 'integrations/chat/web-module-base.json').read_text(encoding='utf-8'))
STACK = json.loads((ROOT / 'deployment/stacks/chat.compose.json').read_text(encoding='utf-8'))


class Module(unittest.TestCase):
    def test_it_is_a_module_of_element_s_plug_in_interface(self):
        self.assertIn('export default class CloudDesk {', MODULE)
        version = re.search(r"static moduleApiVersion = '([^']+)';", MODULE).group(1)
        major = BASE['module_api'].split('.')[0]
        self.assertIn('^%s.0.0' % major, version.split(' || '), 'the interface version Element offers is accepted')
        self.assertIn('async load() {', MODULE)

    def test_a_new_element_image_needs_the_module_checked_again(self):
        self.assertEqual(STACK['services']['web']['image'], BASE['image'],
                         'the chat screen\'s image changed: check the module on the test site (CHAT-5), then update '
                         'integrations/chat/web-module-base.json')

    def test_it_answers_only_the_desk_that_frames_it(self):
        self.assertIn("const DESK = 'https://erp.example.com';", MODULE, 'filled in with the Desk\'s name at render')
        self.assertIn("event.origin !== DESK || event.source !== window.parent || !event.data || "
                      "event.data.source !== 'cloud-desk'", MODULE)
        self.assertIn("if (FRAMED) window.parent.postMessage({ source: 'cloud-session', ...message }, DESK);", MODULE,
                      'messages go to the Desk\'s own address only')
        self.assertEqual(set(re.findall(r'https?://[^\'"\s)]+', MODULE)), {'https://erp.example.com'},
                         'the module talks to nothing else')

    def test_the_desk_s_messages(self):
        for kind in ("data.type === 'look'", "data.type === 'find'", "data.type === 'unsaved?'", "data.type === 'signout'"):
            self.assertIn(kind, MODULE)
        for reply in ("type: 'ready', signedIn: false", "type: 'ready', signedIn: true", "type: 'found', round, ok",
                      "type: 'unsaved', value: draft", "type: 'logout'"):
            self.assertIn(reply, MODULE)
        for reason in ("'signed-out'", "'unsupported'"):
            self.assertIn(reason, MODULE)
        # the mode and size are Element's own settings on this device, never a page zoom
        self.assertIn("store.setValue('baseFontSizeV2', null, 'device', Math.round(16 * font))", MODULE)
        self.assertIn("store.setValue('use_system_theme', null, 'device', true)", MODULE)
        self.assertNotIn('zoom', MODULE)

    def test_the_search_is_element_s_own_over_all_rooms(self):
        self.assertIn("window.mxDispatcher.dispatch({ action: 'focus_search' })", MODULE)
        self.assertIn("input[name=room_message_search]", MODULE)
        self.assertIn("document.querySelector('.mx_RoomSearchAuxPanel')", MODULE)
        self.assertIn("find((control) => (control.textContent || '').trim())", MODULE,
                      'the control with words widens to all rooms; the cancel button has none')

    def test_one_left_pane_and_nothing_people_should_not_use(self):
        hidden = re.search(r'const STYLE = `\n(.*?)\{display:none!important\}', MODULE, re.S).group(1)
        for selector in ('.mx_SpacePanel', '.mx_LeftPanel_roomListContainer>:not(#uf-chat-pane)', '.mx_ToastContainer',
                         '.mx_HomePage_default_buttons', '.mx_RoomSummaryCard_search', '.mx_UserSettingsDialog',
                         '.mx_SpotlightDialog_wrapper', '.mx_SpaceCreateMenu_wrapper'):
            self.assertIn(selector, hidden)
        self.assertIn("['k', 'K', ','].includes(event.key)", MODULE, 'Ctrl+K and Ctrl+, do nothing')
        self.assertIn("'.mx_UserSettingsDialog,.mx_SpotlightDialog,.mx_CreateRoomDialog,.mx_SpaceCreateMenu'", MODULE)
        for heading in ("'People'", "'Other rooms'"):
            self.assertIn(heading, MODULE)

    def test_the_message_box_does_not_speak_of_encryption(self):
        words = json.loads((ROOT / 'integrations/chat/web-module/translations.json').read_text(encoding='utf-8'))
        self.assertEqual(set(words), {'composer|placeholder', 'composer|placeholder_reply', 'composer|placeholder_thread'})
        for text in words.values():
            self.assertNotIn('encrypt', text['en'])
        self.assertEqual(words['composer|placeholder'], {'en': 'Send a message…'})


if __name__ == '__main__':
    unittest.main()

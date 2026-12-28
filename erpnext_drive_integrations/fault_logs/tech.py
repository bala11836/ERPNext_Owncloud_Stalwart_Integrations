"""Which lines of a PC's own technical logs may go into a fault report, and what is dropped (P198; docs/guides/fault-logs.md).

No Frappe and nothing of ours is imported: the thin client carries this same file, and the server uses it again on what comes.
A line goes only when BOTH hold: it begins as a known driver, the memory or watchdog part of the kernel, the window system or
one of the browser engine's own graphics and process files does (`KNOWN`); and nothing in it could be an address, a name, a path
of a person, a title, a quoted text or a secret (`DOUBT`). Otherwise the whole line is dropped, never a part of it.

Left out on purpose, because they can carry titles, addresses or names: a page's console (`CONSOLE`), the browser's network, history and
extension files, audit and firewall lines of the kernel, the product and serial lines of USB things, the network manager, sound and
print services, and Windows' application log. Written with AI assistance (Claude).
"""
import re

LINES_MOST, CHARACTERS_MOST = 40, 200
KNOWN = {
    'kernel': re.compile(
        r'(?:\[drm|i915\b|xe\b|amdgpu\b|radeon\b|nouveau\b|drm\b|simple-framebuffer\b|fbcon\b|'
        r'watchdog:|rcu:|INFO: task \S+ blocked for |INFO: rcu|BUG: |WARNING: CPU|RIP: |Call Trace|'
        r'Out of memory: |oom-kill|Memory cgroup out of memory|Killed process |page allocation failure|'
        r'thermal |CPU\d+: |mce: |ACPI(?: BIOS)? Error|PM: |'
        r'(?:xhci_hcd|ahci|nvme|r8169|e1000e|igb|igc|iwlwifi|pcieport) |usb \d+(?:-[\d.]+)?: (?:reset|USB disconnect|device descriptor read|device not accepting)|'
        r'ata\d+|blk_update_request: |I/O error, dev |Buffer I/O error on dev |SQUASHFS error)'),
    'window': re.compile(r'(?:\d\d:\d\d:\d\d\.\d{3} )?\[(?:ERROR|INFO)\] (?:\[(?:wlr|cage)\] )?\[?(?:backend|render|types|cage|xwayland|output|seat|libseat|util)\b'),
    'graphics': re.compile(r'\[[\d:/.]*(?:ERROR|FATAL|WARNING):(?:gpu|gl|egl|angle|viz|skia|vaapi|vulkan|drm|gbm|wayland|ozone|display|surface|command_buffer|shared_image|context)\w*\.cc[:(]\d+\)?\] '),
    'browser': re.compile(r'\[[\d:/.]*(?:ERROR|FATAL|WARNING):(?:child_process|render_process|browser_child_process|browser_main|zygote|sandbox|memory|oom|watchdog|thread_watcher|hang|crash)\w*\.cc[:(]\d+\)?\] '),
}
_FILE = r'(?:c|cc|h|rs|ko|so)'
DOUBT = re.compile('|'.join((
    r'[^\x20-\x7e]',                                             # anything but plain characters
    r'["`]', r"(?<![A-Za-z])'|'(?![A-Za-z])",                     # a quoted text; the ' of "can't" is none
    r'://', r'@', r'\bwww\.', r'\\', r'\b[A-Za-z]:/', r'~', r'%[0-9A-Fa-f]{2}', r'[?&]\w+=',
    r'(?<![\w.])/(?!dev/(?:sd|nvme|dri|mmcblk|sr|loop)|sys/)',      # a path
    r'\b(?:home|users|root|media|mnt|tmp|documents|downloads)/',
    r'\b[A-Za-z0-9_-]+\.(?!' + _FILE + r'\b)[A-Za-z]{2,}\b',        # a site's name, a file's name
    r'\b\d{1,3}(?:\.\d{1,3}){3}\b', r'\b(?:[0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}\b', r'(?:[0-9A-Fa-f]{0,4}:){3,}[0-9A-Fa-f]{0,4}(?![\w])',
    r'(?<![\w])\+?\d(?:[ -]?\d){9,}(?![\w])',                    # a phone's or a card's number
    r'\b(?!0x)(?=[A-Za-z0-9+/_=-]*\d)(?=[A-Za-z0-9+/_=-]*[A-Za-z])[A-Za-z0-9+/_=-]{24,}',      # a key, a token
    r'\beyJ', r'\b(?!0x)(?=[A-Za-z0-9]*\d)(?=[A-Za-z0-9]*[A-Za-z])[A-Za-z0-9]{16,}',      # and a shorter one, or a part of one
    r'(?i:pass(?:word|wd|phrase|key)|token|secret|cookie|bearer|authori[sz]ation|credential|\bkey\b|title|\burl\b|serial|product:|manufacturer|ssid|\buser\b|email)',
)))


def clean(source, text):
    """This line as it may go, at most 200 characters, or None."""
    if source not in KNOWN or not isinstance(text, str):
        return None
    text = text.strip()
    if not KNOWN[source].match(text) or 'CONSOLE' in text:
        return None
    # The engine's own time stamp and the numbers of its processes look like others' numbers; they go first.
    text = re.sub(r'^\[[\d:/.]*(?=[A-Z]+:)', '[', text)
    if DOUBT.search(re.sub(r'^\d\d:\d\d:\d\d\.\d{3} ', '', text)):
        return None
    return text[:CHARACTERS_MOST].rstrip()

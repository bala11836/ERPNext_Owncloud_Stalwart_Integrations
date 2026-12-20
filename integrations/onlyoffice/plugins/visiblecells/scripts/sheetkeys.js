/*
 * Visible cells: sheet and file keys, the same on a PC and a thin client (P275, owner, 16 December 2026).
 *
 *   Alt+Home / Alt+End
 *               the previous / next sheet (hidden sheets skipped; nothing at the first or last sheet)
 *   Ctrl+PageUp / Ctrl+PageDown
 *               (owner, 20 December 2026, P277: "these both will change with my present request Ctrl+Pg.up/down")
 *               the tab switch wins over ONLYOFFICE's own sheet keys: the editor does nothing but tell the page it
 *               sits in (window.top) with {source: 'cloud-editor-keys', type: 'file-tab', step: -1 | 1}, for the
 *               Desk's tabs on a thin client (on a PC Chrome keeps these keys for its own tabs)
 *   Alt+PageUp / Alt+PageDown
 *               ONLYOFFICE's own again (they were the file keys from 16 to 20 December 2026)
 *   Alt+Up / Alt+Down
 *               ONLYOFFICE's own, untouched (drop-down list, pick from list, a column's filter on its heading); only
 *               the release of Alt that follows is kept from the editor, so its key tips do not cover what opened
 *
 * While a cell is being typed in, or another window of the editor has the keyboard, Alt+Home and Alt+End are left to
 * ONLYOFFICE. Chrome's own Alt+Home (its home page) does not happen: the key is stopped in the editor's page (checked
 * with real key presses in Chromium 156, 16 December 2026). It listens in the editor's page (only possible when the
 * plugin is installed on the document server and shares the editor's origin, like Alt+;). The decision (which key
 * does what) is pure and tested in tests/onlyoffice_visiblecells.test.js.
 */
(function (root, factory) {
    var api = factory();
    if (typeof module === 'object' && module.exports) {
        module.exports = api;
    } else {
        root.VisibleCellsSheetKeys = api;
    }
}(typeof self !== 'undefined' ? self : this, function () {
    'use strict';

    /** The message to the page around the editor (documented in docs/guides/visible-cells.md, section 5). */
    var MESSAGE_SOURCE = 'cloud-editor-keys';

    function keyOf(event) {
        var key = event.key;
        var code = event.keyCode;
        if (key === 'Home' || code === 36) {
            return 'Home';
        }
        if (key === 'End' || code === 35) {
            return 'End';
        }
        if (key === 'PageUp' || code === 33) {
            return 'PageUp';
        }
        if (key === 'PageDown' || code === 34) {
            return 'PageDown';
        }
        if (key === 'ArrowUp' || key === 'Up' || code === 38 || key === 'ArrowDown' || key === 'Down' || code === 40) {
            return 'UpDown';
        }
        return null;
    }

    /**
     * What a key does: 'previousSheet', 'nextSheet', 'previousFile', 'nextFile', 'quiet' (the key goes on to
     * ONLYOFFICE; only the release of Alt is kept from it) or null (left to ONLYOFFICE).
     * state: { editing: a cell is being typed in or another editor window has the keyboard }
     */
    function decide(event, state) {
        var key = keyOf(event);
        if (event.ctrlKey && !event.altKey && !event.metaKey && !event.shiftKey) {
            if (key === 'PageUp') {
                return 'previousFile';
            }
            if (key === 'PageDown') {
                return 'nextFile';
            }
            return null;
        }
        if (!event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) {
            return null;
        }
        if (key === 'PageUp' || key === 'PageDown') {
            return null;
        }
        if (!key || (state && state.editing)) {
            return null;
        }
        if (key === 'UpDown') {
            return 'quiet';
        }
        return key === 'Home' ? 'previousSheet' : 'nextSheet';
    }

    /** The next sheet to show from index `from`, skipping hidden ones; -1 when there is none that way. */
    function nextSheet(from, count, step, isHidden) {
        for (var i = from + step; i >= 0 && i < count; i += step) {
            if (!isHidden(i)) {
                return i;
            }
        }
        return -1;
    }

    // ---- in the editor's page ----

    /** True when the keyboard is in a window or field of the editor's own, not in the sheet. */
    function busyElsewhere(editor, target) {
        var doc = editor.document;
        if (doc.querySelector('.asc-window.modal:not(.hidden)')) {
            var shown = [].some.call(doc.querySelectorAll('.asc-window.modal'), function (w) {
                return w.offsetParent !== null || w.style.display === 'block';
            });
            if (shown) {
                return true;
            }
        }
        var tag = target && target.tagName;
        return (tag === 'INPUT' || tag === 'TEXTAREA' || (target && target.isContentEditable)) && target.id !== 'area_id';
    }

    function showSheet(editor, step) {
        var api = editor.Asc.editor;
        var count = api.asc_getWorksheetsCount();
        var index = nextSheet(api.asc_getActiveWorksheetIndex(), count, step, function (i) {
            return api.asc_isWorksheetHidden(i);
        });
        if (index >= 0) {
            api.asc_showWorksheet(index);
        }
    }

    /*
     * ONLYOFFICE shows its key tips (letters over the toolbar) when Alt is released with no other key seen in between.
     * A key of ours is swallowed before ONLYOFFICE sees it, so the release of Alt that follows is swallowed too
     * (found with real key presses, 16 December 2026: after Alt+; since P253, and over a filter window opened with
     * Alt+Down, the key tips showed and the next letter typed went to them). After Alt+Up / Alt+Down, which go on to
     * ONLYOFFICE, the release is kept from it as well.
     */
    var ALT_HANDLED = '__visibleCellsAltHandled';

    function markAltHandled(editor) {
        editor[ALT_HANDLED] = true;
    }

    function isAltRelease(event) {
        return event.key === 'Alt' || event.keyCode === 18;
    }

    function tellPage(editor, step) {
        try {
            editor.top.postMessage({ source: MESSAGE_SOURCE, type: 'file-tab', step: step }, '*');
        } catch (e) {
            // no page around the editor: nothing to tell
        }
    }

    /**
     * Listen in the editor's page. isEditing() tells whether a cell is being typed in. Returns a function that stops
     * listening.
     */
    function attach(editor, isEditing) {
        var onKey = function (event) {
            if (!event.altKey && !event.ctrlKey) {
                return;
            }
            var name = decide(event, {
                editing: (isEditing && isEditing()) || busyElsewhere(editor, event.target)
            });
            if (!name) {
                return;
            }
            if (event.altKey) {
                markAltHandled(editor);
            }
            if (name === 'quiet') {
                return; // the key itself goes on to ONLYOFFICE
            }
            event.preventDefault();
            event.stopImmediatePropagation();
            try {
                if (name === 'previousSheet' || name === 'nextSheet') {
                    showSheet(editor, name === 'nextSheet' ? 1 : -1);
                } else {
                    tellPage(editor, name === 'nextFile' ? 1 : -1);
                }
            } catch (e) {
                if (editor.console) {
                    editor.console.warn('Visible cells: sheet keys: ' + e);
                }
            }
        };
        var onAltDown = function (event) {
            if (isAltRelease(event) && !event.repeat) {
                editor[ALT_HANDLED] = false;
            }
        };
        var onKeyUp = function (event) {
            if (isAltRelease(event) && editor[ALT_HANDLED]) {
                editor[ALT_HANDLED] = false;
                event.preventDefault();
                event.stopImmediatePropagation();
            }
        };
        editor.addEventListener('keydown', onAltDown, true);
        editor.addEventListener('keydown', onKey, true);
        editor.addEventListener('keyup', onKeyUp, true);
        return function () {
            editor.removeEventListener('keydown', onAltDown, true);
            editor.removeEventListener('keydown', onKey, true);
            editor.removeEventListener('keyup', onKeyUp, true);
        };
    }

    return {
        MESSAGE_SOURCE: MESSAGE_SOURCE,
        decide: decide,
        nextSheet: nextSheet,
        attach: attach,
        markAltHandled: markAltHandled
    };
}));

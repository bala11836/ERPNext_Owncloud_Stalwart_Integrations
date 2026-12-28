// P236: names the companies whose holidays cannot be read, only while that is so (thinclient_sessions/free_time.py).
frappe.ui.form.on('Thin Client Profile Settings', {
  refresh(frm) {
    const notes = (frm.doc.__onload && frm.doc.__onload.holiday_notes) || [];
    frm.set_intro(notes.map((note) => frappe.utils.escape_html(note)).join('<br>'), 'orange');
  },
});

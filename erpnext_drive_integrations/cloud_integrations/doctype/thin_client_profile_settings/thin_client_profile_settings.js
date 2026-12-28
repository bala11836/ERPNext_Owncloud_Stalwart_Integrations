// P236: a row of office hours takes its site from the thin clients' own, and the page names the companies whose holidays
// cannot be read, only while that is so (thinclient_sessions/free_time.py).
const officeSites = (frm) => {
  const names = new Map();
  for (const row of [...(frm.doc.devices || []), ...(frm.doc.sites || [])]) {
    const site = (row.site || '').trim();
    if (site && !names.has(site.toLowerCase())) names.set(site.toLowerCase(), site);
  }
  frm.fields_dict.office_hours.grid.update_docfield_property('site', 'options', [...names.values()].sort());
};

frappe.ui.form.on('Thin Client Profile Settings', {
  refresh(frm) {
    const notes = (frm.doc.__onload && frm.doc.__onload.holiday_notes) || [];
    frm.set_intro(notes.map((note) => frappe.utils.escape_html(note)).join('<br>'), 'orange');
    officeSites(frm);
  },
});
frappe.ui.form.on('Thin Client Device', { site: officeSites });
frappe.ui.form.on('Thin Client Site', { site: officeSites });

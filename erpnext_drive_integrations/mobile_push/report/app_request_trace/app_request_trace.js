// TR-1: the admin's trace of the phone app's requests (portal/trace.py). Read only.
frappe.query_reports['App Request Trace'] = {
  filters: [
    {fieldname: 'user', label: __('Person'), fieldtype: 'Link', options: 'User'},
    {fieldname: 'phone', label: __('Phone'), fieldtype: 'Link', options: 'Field Face Phone'},
    {fieldname: 'limit', label: __('Rows'), fieldtype: 'Int', default: 50},
  ],
};

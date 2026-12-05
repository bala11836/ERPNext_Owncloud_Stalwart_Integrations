"""Our own link page (P182) and the Drive file functions it needs (P181): hook fragment. Feature switch `file_links`
in cloud_features, off unless it is set to true."""
# A link past its time is marked Ended every hour (the page refuses it from the minute it ends, with or without
# this job).
scheduler_events = {"hourly": ["erpnext_drive_integrations.file_links.service.sweep"]}
# The address a recipient opens (www/file_link); the link's secret is in its fragment.
website_route_rules = [{'from_route': '/file-link', 'to_route': 'file_link'}]

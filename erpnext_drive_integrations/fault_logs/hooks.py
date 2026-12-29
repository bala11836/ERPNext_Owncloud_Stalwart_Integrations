"""Fault reports of our PCs: the log's page. The daily deletion is in the app's own hooks.py, outside the switch `fault_logs`."""
website_route_rules = [{'from_route': '/pc-faults', 'to_route': 'pc_faults'}]

from erpnext_drive_integrations.custom_hr.guards import ControlledDocument


class FullRightsWindow(ControlledDocument):
    """Made and closed only through custom_hr/full_rights.py, never in the form. It opens nothing by itself."""
    pass

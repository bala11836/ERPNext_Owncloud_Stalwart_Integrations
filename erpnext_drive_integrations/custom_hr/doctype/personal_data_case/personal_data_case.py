from erpnext_drive_integrations.custom_hr.guards import ControlledDocument


class PersonalDataCase(ControlledDocument):
    """Made and closed only through custom_hr/personal_window.py, never in the form. It opens nothing by itself."""
    pass

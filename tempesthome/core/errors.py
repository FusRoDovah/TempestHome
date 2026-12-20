"""Problems whose message is written for the user."""


class AppError(Exception):
    """Shown as it is. Everything else is logged and reported as an internal error."""


class OfflineError(AppError):
    """GitHub could not be reached."""

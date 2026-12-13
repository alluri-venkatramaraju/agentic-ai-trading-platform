class ConfigurationError(ValueError):
    """The application cannot start with the supplied configuration.

    Surface configuration failures at the CLI boundary without including
    secret values. Missing paper credentials also raise this exception before
    an HTTP request.
    """

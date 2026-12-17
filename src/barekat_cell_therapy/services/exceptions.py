"""Domain exceptions translated into stable HTTP status codes."""


class ResourceConflictError(Exception):
    """Raised when a valid resource is used in an incompatible relationship."""

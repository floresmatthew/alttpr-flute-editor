class ServiceError(Exception):
    """A request the rules do not allow. `kind` tells the web layer how to answer:
    invalid, unauthenticated, forbidden, not_found, conflict or rate_limited."""

    def __init__(self, message, kind="invalid"):
        super().__init__(message)
        self.message = message
        self.kind = kind


def forbidden(msg):
    return ServiceError(msg, "forbidden")


def not_found(msg="Not found."):
    return ServiceError(msg, "not_found")


def sign_in_needed(msg="Sign in first."):
    return ServiceError(msg, "unauthenticated")

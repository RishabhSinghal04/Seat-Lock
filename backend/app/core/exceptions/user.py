from app.core.exceptions.base import ConflictError


class ResourceInUseError(ConflictError):
    default_message = (
        "This record cannot be deleted because other records still reference it."
    )

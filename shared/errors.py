from __future__ import annotations


class FinancialAgentsError(Exception):
    """Base error for the project."""


class ProviderError(FinancialAgentsError):
    """Base error for external provider failures."""


class ProviderTimeoutError(ProviderError):
    """Raised when an external provider times out."""


class ValidationContractError(FinancialAgentsError):
    """Raised when strict contract validation fails."""


class IdempotencyError(FinancialAgentsError):
    """Raised on duplicate or conflicting idempotent requests."""


class WorkflowNotFoundError(FinancialAgentsError):
    """Raised when workflow id is not found."""


class WorkflowApprovalError(FinancialAgentsError):
    """Raised when approval token or state is invalid."""

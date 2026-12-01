"""
Exception hierarchy for inat_dataset_tools.
"""

from typing import Any


class InatDatasetToolsError(Exception):
    """Base exception for all inat_dataset_tools errors."""

    def __init__(self, message: str, details: dict[Any, Any] | None = None):
        super().__init__(message)
        self.message = message
        self.details = details or {}

    def __str__(self) -> str:
        if self.details:
            details_str = ", ".join(f"{k}={v}" for k, v in self.details.items())
            return f"{self.message} ({details_str})"
        return self.message


# Backwards-compatible alias for code migrated from inatML
InatPipelineError = InatDatasetToolsError


class PersistenceError(InatDatasetToolsError):
    """Errors related to persistence layer."""


class DBConnectionError(PersistenceError):
    """Errors related to db connection."""

    def __init__(
        self,
        message: str,
        file: str | None = None,
        details: dict[Any, Any] | None = None,
    ):
        merged: dict[Any, Any] = {"file": str(file)} if file else {}
        if details:
            merged.update(details)
        super().__init__(message, details=merged)

    @property
    def file(self) -> str | None:
        return self.details.get("file")


class DBError(PersistenceError):
    """Errors related to db execution."""

    def __init__(
        self,
        message: str,
        script: str | None = None,
        details: dict[Any, Any] | None = None,
    ):
        merged: dict[Any, Any] = {"script": script} if script else {}
        if details:
            merged.update(details)
        super().__init__(message, details=merged)

    @property
    def script(self) -> str | None:
        return self.details.get("script")


class WorkflowError(InatDatasetToolsError):
    """Errors related to workflow execution."""


class IngestWorkflowError(WorkflowError):
    """Errors related to data ingestion workflow."""


class SourceReadError(IngestWorkflowError):
    """Errors related to reading source data in ingestion."""


class ApiEnrichmentError(IngestWorkflowError):
    """Errors related to api enrichment data in ingestion."""


__all__ = [
    "InatDatasetToolsError",
    "InatPipelineError",
    "PersistenceError",
    "DBConnectionError",
    "DBError",
    "WorkflowError",
    "IngestWorkflowError",
    "SourceReadError",
    "ApiEnrichmentError",
]

"""
inat_dataset_tools: Decoupled iNaturalist client and generic DuckDB/SQL dataset pipeline.

Subpackages:
- ``inat_dataset_tools.inat_client``: Async rate-limited API & photo client.
- ``inat_dataset_tools.sql_pipeline``: Generic DuckDB/SQL folder pipeline & lineage.
- ``inat_dataset_tools.presets.inat``: iNaturalist-specific workflows & SQL suite.
"""

__version__ = "0.2.0"
__all__ = ["__version__"]

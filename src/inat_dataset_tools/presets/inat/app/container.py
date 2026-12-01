import logging
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .config import PipelineConfig


def _resolve(base: Path, raw: str | Path) -> Path:
    p = Path(raw)
    return p if p.is_absolute() else (base / p).resolve()


@dataclass
class Dependencies:
    """
    Container for iNat preset dependencies, driven by PipelineConfig.
    """

    logger: logging.Logger
    project_root: Path
    package_root: Path
    log_path: Path
    version: str
    git_branch: str
    config: PipelineConfig = field(default_factory=PipelineConfig)

    def __post_init__(self):
        p = self.config.paths
        self.RAW_DB_PATH = _resolve(self.project_root, p.db_path)
        self._DATA_FOLDER = self.RAW_DB_PATH.parent
        self._RAW_DATA_FOLDER = _resolve(self.project_root, p.raw_data_dir)
        self._PROCESSED_DATA_FOLDER = _resolve(self.project_root, p.processed_data_dir)

        self.PHOTO_PARENT_FOLDER = _resolve(self.project_root, p.photos_dir)
        self.FEATURES_FOLDER = _resolve(self.project_root, p.features_dir)
        self.FEATURES_FOLDER.mkdir(parents=True, exist_ok=True)

        self.S3_METADATA_URL = self.config.s3.base_url
        self.DUCKDB_EXTENSIONS = list(p.extensions)

        self.QUERY_FOLDER = (
            _resolve(self.project_root, p.query_dir)
            if p.query_dir
            else self.package_root / "queries"
        )
        self.SQL_API_PATH = self.QUERY_FOLDER / "api"
        self.SQL_STAGE_PATH = self.QUERY_FOLDER / "stage"
        self.SQL_FEATURES_PATH = self.QUERY_FOLDER / "features"
        self.SQL_SCHEMA_RAW_PATH = self.QUERY_FOLDER / "schema" / "raw"
        self.SQL_SCHEMA_PATH = self.QUERY_FOLDER / "schema" / "main"
        self.SQL_MACROS_PATH = self.QUERY_FOLDER / "macros"

    def to_dict(self) -> dict:
        """Serialize config for logging."""
        return asdict(self)

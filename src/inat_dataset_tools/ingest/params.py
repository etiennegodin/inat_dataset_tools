from dataclasses import dataclass


@dataclass
class IngestCSVParams:
    source_dir: str
    ignore: bool = True

    def __post_init__(self) -> None:
        self.source_dir = f"{self.source_dir}/*.csv"


@dataclass
class IngestS3Params:
    s3_path: str
    source_function: str = "read_csv_auto"
    source_options: str = ", header=true, sep='\t', ignore_errors=true"


@dataclass
class IngestPhotosParams:
    extension: str = "jpg"
    size: str = "medium"
    item_id: str = "photo_id"
    label: str | None = None

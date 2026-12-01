# inat_dataset_tools

Shared iNaturalist dataset ingestion, staging, DuckDB SQL runner, lineage tracking, and feature engineering tools — extracted and merged from `inatML` and `inat-phenology-cv`.

## Installation

### Editable install (recommended for local dev)
```bash
pip install -e /home/etienne/projects/inat_dataset_tools
```

### As a Git Submodule (like `external/dinov3` in `inat-phenology-cv`)
```bash
git submodule add <repo-url-or-local-path> external/inat_dataset_tools
pip install -e external/inat_dataset_tools
```

Or without installing, add `external/inat_dataset_tools/src` to `sys.path`:
```python
from pathlib import Path
import sys

tools_src = Path(__file__).resolve().parents[3] / "external" / "inat_dataset_tools" / "src"
if str(tools_src) not in sys.path:
    sys.path.insert(0, str(tools_src))

from inat_dataset_tools.inat_client import make_client, EndpointConfig, PhotoConfig
```

## CLI Usage

```bash
inat-tools --help
inat-tools --project-dir /path/to/project ingest api
inat-tools --project-dir /path/to/project ingest photos -r 300 -c 50
inat-tools --project-dir /path/to/project stage
inat-tools --project-dir /path/to/project features
```

## Components
- `inat_dataset_tools.inat_client`: Merged async rate-limited iNaturalist API & photo clients (`BatchEndpointClient`, `ParametrizedEndpointClient`, `PhotoClient`, `RateLimiterFetcher`, `BinaryFetcher`, `DuckDbWriter`, `LocalBinaryWriter`, `make_client`).
- `inat_dataset_tools.db`: `DuckDBAdapter`, `DuckDbSQL`, `SQLEngine`, and `LineageTracker`.
- `inat_dataset_tools.workflows`: Non-training ingestion (`local`, `s3`, `api`, `photos`), `stage`, and `features` workflows.
- `inat_dataset_tools.queries`: Bundled SQL schemas, macros, staging, split, and feature queries.

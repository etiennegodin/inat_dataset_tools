import asyncio

import pytest

from inat_dataset_tools.ingest import ingest_photos_workflow
from inat_dataset_tools.presets.inatml.queries.params import IngestPhotosParams


@pytest.mark.parametrize(
    ("label", "item", "expected_subfolder"),
    [
        (None, {"photo_id": 123}, None),
        ("class_id", {"photo_id": 123, "class_id": 456}, "456"),
    ],
)
def test_worker_uses_optional_label_for_subfolder(
    monkeypatch, label, item, expected_subfolder
):
    queue = asyncio.Queue()
    queue.put_nowait(item)
    queue.put_nowait(None)
    downloaded = []

    async def record_download(*args):
        downloaded.append(args)

    class Progress:
        def update(self, amount):
            pass

    monkeypatch.setattr(ingest_photos_workflow, "_download_photo", record_download)

    asyncio.run(
        ingest_photos_workflow.worker(
            queue,
            object(),
            object(),
            object(),
            object(),
            IngestPhotosParams(item_id="photo_id", label=label),
            Progress(),
        )
    )

    assert len(downloaded) == 1
    assert downloaded[0][5] == expected_subfolder

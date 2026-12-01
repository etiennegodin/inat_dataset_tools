import logging

from ..app.container import Dependencies
from ....sql_pipeline.db import DuckDBAdapter

logger = logging.getLogger(__name__)


def execute(deps: Dependencies):
    with DuckDBAdapter(deps.RAW_DB_PATH) as con:
        # Check observations
        s3_url = deps.S3_METADATA_URL + "observations.csv.gz"
        logger.info(f"Checking S3 file: {s3_url}")
        try:
            res = con.execute(
                f"""DESCRIBE SELECT *
                FROM read_csv_auto('{s3_url}', header=true, sep='\\t');"""
            )
            logger.info("Observations schema:")
            for row in res.fetchall():
                logger.info(f"  {row[0]}: {row[1]}")

            # Check taxa
            s3_url = deps.S3_METADATA_URL + "taxa.csv.gz"
            logger.info(f"Checking S3 file: {s3_url}")
            res = con.execute(
                f"""DESCRIBE SELECT *
                FROM read_csv_auto('{s3_url}', header=true, sep='\\t');"""
            )
            logger.info("Taxa schema:")
            for row in res.fetchall():
                logger.info(f"  {row[0]}: {row[1]}")

            # Check photos
            s3_url = deps.S3_METADATA_URL + "photos.csv.gz"
            logger.info(f"Checking S3 file: {s3_url}")
            res = con.execute(
                f"""DESCRIBE SELECT *
                FROM read_csv_auto('{s3_url}', header=true, sep='\\t');"""
            )
            logger.info("Photos schema:")
            for row in res.fetchall():
                logger.info(f"  {row[0]}: {row[1]}")

        except Exception as e:
            logger.error(f"Error checking S3: {e}")
            raise e

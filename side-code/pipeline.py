
# your_project/pipelines.py
from __future__ import annotations
from collections import defaultdict
from pathlib import Path
from typing import Dict, List

import pandas as pd

class ParquetWriterPipeline:
    """
    Buffers items per _job_id and writes a parquet file per job on close.
    Filename pattern: {output_dir}/{job_id}.parquet
    """

    def __init__(self, output_dir: str = None):
        self.output_dir = output_dir
        self.buffers: Dict[str, List[dict]] = defaultdict(list)

    @classmethod
    def from_crawler(cls, crawler):
        # Fetch from your Config if attached to spider, else project settings / env
        output_dir = None
        return cls(output_dir=output_dir)

    def open_spider(self, spider):
        # Prefer Config if present
        out = getattr(spider.cfg, "output_dir", None) or self.output_dir or "output"
        self.output_dir = Path(out)
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def process_item(self, item, spider):
        job_id = item.get("_job_id", "default")
        self.buffers[job_id].append(dict(item))
        return item

    def close_spider(self, spider):
        for job_id, rows in self.buffers.items():
            if not rows:
                continue
            # Drop pipeline-only fields if you don’t want them in parquet
            df = pd.DataFrame(rows)
            path = self.output_dir / f"{job_id}.parquet"
            df.to_parquet(path, index=False)
            spider.logger.info(f"Wrote {len(df)} rows to {path}")

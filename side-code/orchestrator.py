
# main.py
from __future__ import annotations
import asyncio
from pathlib import Path

from scrapy.crawler import CrawlerProcess
from scrapy.utils.project import get_project_settings

# === Your modules ===
# from your.config_module import Config
# from your.query_module import Query
from your_project.spiders.html_table_spider import HtmlTableSpider

class Config:
    """Example shim to align with what you already have."""
    def __init__(self, login_url, username, password, selectors_dict, output_dir="output"):
        self.login = type("Login", (), {
            "url": login_url,
            "username": username,
            "password": password
        })
        self.selectors = type("Selectors", (), selectors_dict)  # dot-access to nested keys
        self.output_dir = output_dir

def dict_to_obj(d):
    if isinstance(d, dict):
        return type("Obj", (), {k: dict_to_obj(v) for k, v in d.items()})
    return d

if __name__ == "__main__":
    # 1) Load your real Config + selectors (replace with your modules)
    import yaml
    with open("config/_config.yaml", "r") as f:
        base_cfg = yaml.safe_load(f)
    with open("config/selectors.yaml", "r") as f:
        selectors_yaml = yaml.safe_load(f)

    cfg = Config(
        login_url=base_cfg["login"]["url"],
        username=base_cfg["login"]["username"],
        password=base_cfg["login"]["password"],
        selectors_dict=dict_to_obj(selectors_yaml).__dict__,
        output_dir=base_cfg.get("output_dir", "output"),
    )

    # 2) Generate target URLs (replace with your Query class)
    # targets = Query(...).to_urls()
    targets = base_cfg["targets"]  # or pass in via CLI/args

    # 3) Start crawler
    settings = get_project_settings()
    process = CrawlerProcess(settings=settings)
    process.crawl(HtmlTableSpider, config=cfg, targets=targets)
    process.start()

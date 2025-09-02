
# your_project/settings.py
BOT_NAME = "your_project"
SPIDER_MODULES = ["your_project.spiders"]
NEWSPIDER_MODULE = "your_project.spiders"

# Playwright integration
TWISTED_REACTOR = "twisted.internet.asyncioreactor.AsyncioSelectorReactor"
DOWNLOAD_HANDLERS = {
    "http": "scrapy_playwright.handler.ScrapyPlaywrightDownloadHandler",
    "https": "scrapy_playwright.handler.ScrapyPlaywrightDownloadHandler",
}
PLAYWRIGHT_BROWSER_TYPE = "chromium"
PLAYWRIGHT_DEFAULT_NAVIGATION_TIMEOUT = 60_000  # ms
PLAYWRIGHT_LAUNCH_OPTIONS = {"headless": True}

# Be conservative at first; you can raise these later
CONCURRENT_REQUESTS = 2
PLAYWRIGHT_MAX_PAGES_PER_CONTEXT = 8

# Pipelines
ITEM_PIPELINES = {
    "your_project.pipelines.ParquetWriterPipeline": 300,
}

# Logging
LOG_LEVEL = "INFO"

# Site Crawler

This project is a Scrapy-based web crawler. Configure the target site(s) from
one central place and run the crawler to write output into the `output` folder.

## Configuration

- Edit `crawling/settings.py` to set the spider name, `ALLOWED_DOMAINS`, and
  `START_URLS`. Example defaults are set to crawl `bprnaribi.co.id`.
- Output path and other project-level settings are in `crawling/settings.py`.

## Quick start

1. Activate the virtual environment (Windows PowerShell):

```powershell
& .\venv\Scripts\Activate.ps1
```

2. Install dependencies (if needed):

```powershell
pip install -r crawling/requirements.txt
```

3. Run the crawler (use the `SPIDER_NAME` from `crawling/spider_config.py`):

```powershell
cd crawling
scrapy crawl site_crawler
```

4. Output will be written to the `output` folder by default as configured in
   `crawling/settings.py`.

## Notes

- To change the output file or format, edit the `FEEDS` setting in
  `crawling/settings.py`.
- To create multiple different crawls, add additional configuration blocks or
  additional config files and reference them from new spiders.

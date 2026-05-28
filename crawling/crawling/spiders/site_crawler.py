import re
from urllib.parse import urlparse

import scrapy
from bs4 import BeautifulSoup
from scrapy.exceptions import CloseSpider
from scrapy.linkextractors import LinkExtractor
from scrapy.spiders import CrawlSpider, Rule

from crawling.settings import ALLOWED_DOMAINS, SPIDER_NAME, START_URLS


class SiteCrawlerSpider(CrawlSpider):
    name = SPIDER_NAME
    allowed_domains = ALLOWED_DOMAINS
    start_urls = START_URLS

    rules = (
        Rule(LinkExtractor(allow=()), callback="parse_item", follow=True),
    )

    def __init__(self, start_url=None, allowed_domains=None, max_pages=None, output_file=None, output_format=None, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.output_file = output_file
        self.output_format = (output_format or "jsonl").strip().lower()

        if start_url:
            self.start_urls = [start_url]

        if allowed_domains:
            self.allowed_domains = [
                domain.strip().replace("https://", "").replace("http://", "").strip("/")
                for domain in allowed_domains.split(",")
                if domain.strip()
            ]
        elif start_url:
            parsed = urlparse(start_url)
            self.allowed_domains = [parsed.netloc.replace("www.", "")]

        self.max_pages = int(max_pages) if max_pages and str(max_pages).isdigit() else None
        self.pages_crawled = 0

    def parse_start_url(self, response):
        yield from self.parse_item(response)

    def parse_item(self, response):
        if not isinstance(response, scrapy.http.HtmlResponse):
            return

        self.pages_crawled += 1

        soup = BeautifulSoup(response.text, "html.parser")

        for element in soup(["script", "style", "header", "footer", "nav", "aside", "meta"]):
            element.extract()

        text = soup.get_text(separator=" ", strip=True)
        clean_text = re.sub(r"\s+", " ", text).strip()

        if clean_text:
            yield {
                "url": response.url,
                "content": clean_text,
            }

        if self.max_pages and self.pages_crawled >= self.max_pages:
            raise CloseSpider(reason=f"max_pages_reached_{self.max_pages}")

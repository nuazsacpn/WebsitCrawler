import scrapy
from scrapy.spiders import CrawlSpider, Rule
from scrapy.linkextractors import LinkExtractor
from bs4 import BeautifulSoup
import re

from crawling.settings import SPIDER_NAME, ALLOWED_DOMAINS, START_URLS


class SiteCrawlerSpider(CrawlSpider):
    name = SPIDER_NAME
    allowed_domains = ALLOWED_DOMAINS
    start_urls = START_URLS

    rules = (
        Rule(LinkExtractor(allow=()), callback='parse_item', follow=True),
    )

    def parse_item(self, response):
        if not isinstance(response, scrapy.http.HtmlResponse):
            return

        soup = BeautifulSoup(response.text, 'html.parser')

        for element in soup(["script", "style", "header", "footer", "nav", "aside", "meta"]):
            element.extract()

        text = soup.get_text(separator=' ', strip=True)
        
        clean_text = re.sub(r'\s+', ' ', text).strip()

        if clean_text:
            yield {
                'url': response.url,
                'content': clean_text
            }
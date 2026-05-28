import csv
import json
from pathlib import Path


class MultiFormatWriterPipeline:
    """Write items immediately so the Flask UI can preview rows in realtime."""

    def open_spider(self, spider):
        output_file = getattr(spider, "output_file", None)
        self.output_format = getattr(spider, "output_format", None) or "jsonl"
        self.file = None
        self.csv_writer = None
        self.json_first_item = True

        if self.output_format not in {"jsonl", "json", "csv", "txt"}:
            self.output_format = "jsonl"

        if not output_file:
            return

        output_path = Path(output_file)
        if not output_path.is_absolute():
            output_path = Path.cwd() / output_path

        output_path.parent.mkdir(parents=True, exist_ok=True)
        newline = "" if self.output_format == "csv" else None
        if newline is None:
            self.file = output_path.open("w", encoding="utf-8")
        else:
            self.file = output_path.open("w", encoding="utf-8", newline=newline)

        if self.output_format == "json":
            self.file.write("[\n")
            self.file.flush()
        elif self.output_format == "csv":
            self.csv_writer = csv.DictWriter(self.file, fieldnames=["url", "content"])
            self.csv_writer.writeheader()
            self.file.flush()

    def process_item(self, item, spider):
        if not self.file:
            return item

        row = {
            "url": str(item.get("url", "")),
            "content": str(item.get("content", "")),
        }

        if self.output_format == "jsonl":
            self.file.write(json.dumps(row, ensure_ascii=False) + "\n")
        elif self.output_format == "json":
            if not self.json_first_item:
                self.file.write(",\n")
            self.file.write(json.dumps(row, ensure_ascii=False, indent=2))
            self.json_first_item = False
        elif self.output_format == "csv":
            self.csv_writer.writerow(row)
        elif self.output_format == "txt":
            self.file.write(f"URL: {row['url']}\n")
            self.file.write(f"CONTENT: {row['content']}\n")
            self.file.write("---\n")

        self.file.flush()
        return item

    def close_spider(self, spider):
        if not self.file:
            return
        if self.output_format == "json":
            self.file.write("\n]\n")
        self.file.close()


# Backward-compatible alias for older settings/imports.
JsonLinesWriterPipeline = MultiFormatWriterPipeline


class CrawlingPipeline:
    def process_item(self, item, spider):
        return item

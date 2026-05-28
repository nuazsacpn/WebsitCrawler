from __future__ import annotations

import csv
import json
import os
import re
import signal
import subprocess
import sys
import threading
import uuid
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

from flask import Flask, Response, flash, jsonify, redirect, render_template, request, send_from_directory, url_for

PROJECT_ROOT = Path(__file__).resolve().parent
SCRAPY_ROOT = PROJECT_ROOT / "crawling"
OUTPUT_ROOT = PROJECT_ROOT / "output"
OUTPUT_ROOT.mkdir(exist_ok=True)

app = Flask(__name__)
app.secret_key = "change-this-secret-key"

JOBS: dict[str, dict] = {}
JOBS_LOCK = threading.Lock()

SUPPORTED_OUTPUT_FORMATS = {
    "jsonl": "JSON Lines (.jsonl)",
    "json": "JSON Array (.json)",
    "csv": "CSV (.csv)",
    "txt": "Text (.txt)",
}
PREVIEW_LIMIT = 100
ACTIVE_STATUSES = {"running", "cancelling"}


def sanitize_output_format(value: str | None) -> str:
    output_format = (value or "jsonl").strip().lower().lstrip(".")
    return output_format if output_format in SUPPORTED_OUTPUT_FORMATS else "jsonl"


def sanitize_filename(value: str, output_format: str = "jsonl") -> str:
    output_format = sanitize_output_format(output_format)
    name = re.sub(r"[^a-zA-Z0-9_.-]+", "_", value.strip())
    name = name.strip("._") or "crawler_output"

    suffixes = [f".{item}" for item in SUPPORTED_OUTPUT_FORMATS]
    lowered = name.lower()
    for suffix in suffixes:
        if lowered.endswith(suffix):
            name = name[: -len(suffix)]
            break

    name = name.strip("._") or "crawler_output"
    return f"{name}.{output_format}"


def get_default_domain(url: str) -> str:
    parsed = urlparse(url)
    return parsed.netloc.replace("www.", "")


def validate_url(url: str) -> str | None:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return "URL harus lengkap dan diawali http:// atau https://."
    return None


def get_output_format_from_name(filename: str | None) -> str:
    if not filename:
        return "jsonl"
    suffix = Path(filename).suffix.lower().lstrip(".")
    return suffix if suffix in SUPPORTED_OUTPUT_FORMATS else "jsonl"


def normalize_preview_row(row: dict | None) -> dict:
    row = row or {}
    return {
        "url": str(row.get("url") or "-"),
        "content": str(row.get("content") or ""),
    }


def read_jsonl_preview(file_path: Path, limit: int = PREVIEW_LIMIT) -> list[dict]:
    rows: list[dict] = []
    with file_path.open("r", encoding="utf-8", errors="replace") as handle:
        for line in handle:
            if len(rows) >= limit:
                break
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(normalize_preview_row(json.loads(line)))
            except json.JSONDecodeError:
                rows.append({"url": "-", "content": line})
    return rows


def read_json_preview(file_path: Path, limit: int = PREVIEW_LIMIT) -> list[dict]:
    text = file_path.read_text(encoding="utf-8", errors="replace").strip()
    if not text:
        return []

    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        # During an active crawl, the JSON array may not have the closing bracket yet.
        partial = text.rstrip()
        if partial.endswith(","):
            partial = partial[:-1]
        if not partial.endswith("]"):
            partial = f"{partial}]"
        try:
            data = json.loads(partial)
        except json.JSONDecodeError:
            return []

    if isinstance(data, dict):
        data = [data]
    if not isinstance(data, list):
        return []
    return [normalize_preview_row(item if isinstance(item, dict) else {"content": item}) for item in data[:limit]]


def read_csv_preview(file_path: Path, limit: int = PREVIEW_LIMIT) -> list[dict]:
    rows: list[dict] = []
    with file_path.open("r", encoding="utf-8-sig", newline="", errors="replace") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            if len(rows) >= limit:
                break
            rows.append(normalize_preview_row(row))
    return rows


def read_txt_preview(file_path: Path, limit: int = PREVIEW_LIMIT) -> list[dict]:
    text = file_path.read_text(encoding="utf-8", errors="replace")
    rows: list[dict] = []
    current_url = "-"
    current_content: list[str] = []

    def push_current() -> None:
        nonlocal current_url, current_content
        content = " ".join(part.strip() for part in current_content if part.strip()).strip()
        if current_url != "-" or content:
            rows.append({"url": current_url, "content": content})
        current_url = "-"
        current_content = []

    for line in text.splitlines():
        if len(rows) >= limit:
            break
        stripped = line.strip()
        if stripped.startswith("URL: "):
            push_current()
            current_url = stripped[5:].strip() or "-"
        elif stripped.startswith("CONTENT: "):
            current_content.append(stripped[9:].strip())
        elif stripped and not stripped.startswith("---"):
            current_content.append(stripped)

    if len(rows) < limit:
        push_current()

    return rows[:limit]


def read_preview(file_path: Path | None, limit: int = PREVIEW_LIMIT) -> list[dict]:
    if not file_path or not file_path.exists():
        return []

    output_format = get_output_format_from_name(file_path.name)
    try:
        if output_format == "json":
            return read_json_preview(file_path, limit)
        if output_format == "csv":
            return read_csv_preview(file_path, limit)
        if output_format == "txt":
            return read_txt_preview(file_path, limit)
        return read_jsonl_preview(file_path, limit)
    except OSError:
        return []


def count_rows(file_path: Path | None) -> int:
    if not file_path or not file_path.exists():
        return 0
    return len(read_preview(file_path, limit=1_000_000))


def find_running_job_by_output(filename: str | None) -> dict | None:
    if not filename:
        return None

    with JOBS_LOCK:
        for job in JOBS.values():
            if job.get("output_name") == filename and job.get("status") in ACTIVE_STATUSES:
                public_job = {key: value for key, value in job.items() if key != "process"}
                return public_job
    return None


def list_outputs() -> list[dict]:
    running_names: set[str] = set()
    files = []

    with JOBS_LOCK:
        active_jobs = [
            {key: value for key, value in job.items() if key != "process"}
            for job in JOBS.values()
            if job.get("status") in ACTIVE_STATUSES
        ]

    for job in active_jobs:
        output_path = OUTPUT_ROOT / job["output_name"]
        running_names.add(job["output_name"])
        stat = output_path.stat() if output_path.exists() else None
        files.append(
            {
                "name": job["output_name"],
                "format": get_output_format_from_name(job["output_name"]).upper(),
                "size_kb": round((stat.st_size if stat else 0) / 1024, 2),
                "modified_at": "Sedang berjalan" if job.get("status") == "running" else "Sedang dibatalkan",
                "rows": count_rows(output_path),
                "is_running": True,
                "job_id": job["id"],
            }
        )

    pattern_files: list[Path] = []
    for output_format in SUPPORTED_OUTPUT_FORMATS:
        pattern_files.extend(OUTPUT_ROOT.glob(f"*.{output_format}"))

    unique_files = {file_path.resolve(): file_path for file_path in pattern_files}.values()
    for file_path in sorted(unique_files, key=lambda path: path.stat().st_mtime, reverse=True):
        if file_path.name in running_names:
            continue
        stat = file_path.stat()
        files.append(
            {
                "name": file_path.name,
                "format": get_output_format_from_name(file_path.name).upper(),
                "size_kb": round(stat.st_size / 1024, 2),
                "modified_at": datetime.fromtimestamp(stat.st_mtime).strftime("%d %b %Y %H:%M"),
                "rows": count_rows(file_path),
                "is_running": False,
                "job_id": None,
            }
        )
    return files


def build_crawler_command(start_url: str, allowed_domains: str, max_pages: str, output_name: str, output_format: str) -> list[str]:
    return [
        sys.executable,
        "-m",
        "scrapy",
        "crawl",
        "site_crawler",
        "-a",
        f"start_url={start_url}",
        "-a",
        f"allowed_domains={allowed_domains}",
        "-a",
        f"max_pages={max_pages}",
        "-a",
        f"output_file=../output/{output_name}",
        "-a",
        f"output_format={output_format}",
    ]


def get_request_payload(form_data) -> tuple[dict | None, str | None]:
    start_url = form_data.get("start_url", "").strip()
    allowed_domains_raw = form_data.get("allowed_domains", "").strip()
    max_pages = form_data.get("max_pages", "50").strip()
    output_format = sanitize_output_format(form_data.get("output_format"))
    output_name = sanitize_filename(form_data.get("output_name", "crawler_output"), output_format)

    error = validate_url(start_url)
    if error:
        return None, error

    if not max_pages.isdigit() or int(max_pages) < 1:
        return None, "Max pages harus berupa angka minimal 1."

    allowed_domains = allowed_domains_raw or get_default_domain(start_url)

    return (
        {
            "start_url": start_url,
            "allowed_domains": allowed_domains,
            "max_pages": max_pages,
            "output_name": output_name,
            "output_format": output_format,
        },
        None,
    )


def set_job(job_id: str, **updates) -> None:
    with JOBS_LOCK:
        if job_id in JOBS:
            JOBS[job_id].update(updates)


def terminate_process(process: subprocess.Popen | None) -> bool:
    if process is None or process.poll() is not None:
        return False

    try:
        if os.name == "nt":
            process.terminate()
        else:
            os.killpg(os.getpgid(process.pid), signal.SIGTERM)
        return True
    except Exception:
        try:
            process.kill()
            return True
        except Exception:
            return False


def run_crawler_job(job_id: str, command: list[str], output_name: str) -> None:
    output_path = OUTPUT_ROOT / output_name
    log_path = OUTPUT_ROOT / f"{output_path.stem}.log"

    if output_path.exists():
        output_path.unlink()

    popen_kwargs = {
        "cwd": SCRAPY_ROOT,
        "stdout": subprocess.PIPE,
        "stderr": subprocess.STDOUT,
        "text": True,
        "bufsize": 1,
    }
    if os.name != "nt":
        popen_kwargs["start_new_session"] = True

    process = subprocess.Popen(command, **popen_kwargs)
    set_job(job_id, pid=process.pid, process=process)

    with JOBS_LOCK:
        should_cancel_immediately = bool(JOBS.get(job_id, {}).get("cancel_requested"))
    if should_cancel_immediately:
        terminate_process(process)

    logs: list[str] = []
    return_code = 1
    try:
        assert process.stdout is not None
        for line in process.stdout:
            logs.append(line)
            if len(logs) > 1200:
                logs = logs[-1200:]
            log_path.write_text("".join(logs), encoding="utf-8")
        return_code = process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        terminate_process(process)
        return_code = process.wait()
        logs.append("\nCrawler dihentikan karena proses tidak merespons.\n")
    except Exception as exc:
        terminate_process(process)
        return_code = 1
        logs.append(f"\nUnexpected error: {exc}\n")

    log_path.write_text("".join(logs), encoding="utf-8")
    total_rows = count_rows(output_path)

    with JOBS_LOCK:
        current_job = dict(JOBS.get(job_id, {}))
    was_cancelled = bool(current_job.get("cancel_requested"))

    if was_cancelled:
        set_job(
            job_id,
            status="cancelled",
            is_success=False,
            message=f"Crawler dibatalkan. {total_rows} halaman yang sudah masuk tetap tersimpan ke {output_name}.",
            finished_at=datetime.now().isoformat(),
            rows=total_rows,
            return_code=return_code,
            process=None,
        )
    elif return_code == 0:
        set_job(
            job_id,
            status="finished",
            is_success=True,
            message=f"Crawler selesai. {total_rows} halaman tersimpan ke {output_name}.",
            finished_at=datetime.now().isoformat(),
            rows=total_rows,
            return_code=return_code,
            process=None,
        )
    else:
        set_job(
            job_id,
            status="failed",
            is_success=False,
            message="Crawler gagal dijalankan. Lihat log di folder output untuk detail error.",
            finished_at=datetime.now().isoformat(),
            rows=total_rows,
            return_code=return_code,
            process=None,
        )


@app.get("/")
def index():
    selected_file = request.args.get("file")
    selected_path = OUTPUT_ROOT / selected_file if selected_file else None
    preview_rows = read_preview(selected_path, limit=PREVIEW_LIMIT) if selected_path and selected_path.exists() else []
    running_job = find_running_job_by_output(selected_file)

    return render_template(
        "index.html",
        outputs=list_outputs(),
        preview_rows=preview_rows,
        selected_file=selected_file,
        selected_format=get_output_format_from_name(selected_file),
        running_job=running_job,
        default_url="https://www.bprnaribi.co.id/",
        default_domain="bprnaribi.co.id",
        output_formats=SUPPORTED_OUTPUT_FORMATS,
        default_output_format="jsonl",
    )


@app.post("/crawl")
def crawl():
    payload, error = get_request_payload(request.form)
    if error:
        flash(error, "error")
        return redirect(url_for("index"))

    assert payload is not None
    output_name = payload["output_name"]
    output_path = OUTPUT_ROOT / output_name
    command = build_crawler_command(**payload)

    try:
        result = subprocess.run(
            command,
            cwd=SCRAPY_ROOT,
            capture_output=True,
            text=True,
            timeout=600,
            check=False,
        )
    except subprocess.TimeoutExpired:
        flash("Crawler berhenti karena timeout 10 menit. Coba kecilkan Max Pages.", "error")
        return redirect(url_for("index"))

    log_text = "\n".join([result.stdout.strip(), result.stderr.strip()]).strip()
    log_path = OUTPUT_ROOT / f"{output_path.stem}.log"
    log_path.write_text(log_text, encoding="utf-8")

    if result.returncode != 0:
        flash("Crawler gagal dijalankan. Lihat log di folder output untuk detail error.", "error")
        return redirect(url_for("index", file=output_name))

    total_rows = count_rows(output_path)
    flash(f"Crawler selesai. {total_rows} halaman tersimpan ke {output_name}.", "success")
    return redirect(url_for("index", file=output_name))


@app.post("/crawl/start")
def crawl_start():
    payload, error = get_request_payload(request.form)
    if error:
        return jsonify({"ok": False, "message": error}), 400

    assert payload is not None
    output_name = payload["output_name"]
    output_path = OUTPUT_ROOT / output_name
    command = build_crawler_command(**payload)
    job_id = uuid.uuid4().hex

    with JOBS_LOCK:
        JOBS[job_id] = {
            "id": job_id,
            "status": "running",
            "is_success": None,
            "message": "Crawler sedang berjalan...",
            "created_at": datetime.now().isoformat(),
            "finished_at": None,
            "output_name": output_name,
            "output_format": payload["output_format"],
            "rows": 0,
            "pid": None,
            "process": None,
            "return_code": None,
            "cancel_requested": False,
        }

    thread = threading.Thread(target=run_crawler_job, args=(job_id, command, output_name), daemon=True)
    thread.start()

    return jsonify(
        {
            "ok": True,
            "job_id": job_id,
            "selected_file": output_name,
            "selected_format": payload["output_format"],
            "preview_rows": [],
            "rows": count_rows(output_path),
            "outputs": list_outputs(),
        }
    )


@app.post("/crawl/cancel/<job_id>")
def crawl_cancel(job_id: str):
    with JOBS_LOCK:
        job = JOBS.get(job_id)
        if not job:
            return jsonify({"ok": False, "message": "Job tidak ditemukan."}), 404
        if job.get("status") not in ACTIVE_STATUSES:
            return jsonify({"ok": False, "message": "Crawler sudah tidak berjalan."}), 409
        job["cancel_requested"] = True
        job["status"] = "cancelling"
        job["message"] = "Crawler sedang dibatalkan..."
        process = job.get("process")

    terminated = terminate_process(process)
    return jsonify(
        {
            "ok": True,
            "message": "Permintaan cancel dikirim." if terminated else "Crawler sedang menyelesaikan proses cancel.",
        }
    )


@app.get("/crawl/status/<job_id>")
def crawl_status(job_id: str):
    with JOBS_LOCK:
        job = {key: value for key, value in JOBS.get(job_id, {}).items() if key != "process"}

    if not job:
        return jsonify({"ok": False, "message": "Job tidak ditemukan."}), 404

    output_name = job["output_name"]
    output_path = OUTPUT_ROOT / output_name
    rows = count_rows(output_path)
    preview_rows = read_preview(output_path, limit=PREVIEW_LIMIT)

    if job.get("status") == "running":
        message = f"Crawler sedang berjalan... {rows} halaman sudah masuk ke preview."
    elif job.get("status") == "cancelling":
        message = f"Crawler sedang dibatalkan... {rows} halaman sudah tersimpan sementara."
    else:
        message = job.get("message") or "Crawler selesai."

    return jsonify(
        {
            "ok": True,
            "job_id": job_id,
            "status": job.get("status"),
            "is_success": job.get("is_success"),
            "message": message,
            "selected_file": output_name,
            "selected_format": get_output_format_from_name(output_name),
            "rows": rows,
            "preview_rows": preview_rows,
            "outputs": list_outputs(),
            "download_url": url_for("download_output", filename=output_name),
            "raw_url": url_for("raw_output", filename=output_name),
        }
    )


@app.get("/outputs")
def outputs_status():
    return jsonify({"ok": True, "outputs": list_outputs()})


@app.get("/outputs/<path:filename>")
def download_output(filename: str):
    return send_from_directory(OUTPUT_ROOT, filename, as_attachment=True)


@app.get("/outputs/<path:filename>/raw")
def raw_output(filename: str):
    file_path = OUTPUT_ROOT / filename
    if not file_path.exists():
        return Response("File tidak ditemukan.", status=404)
    mimetype_by_format = {
        "jsonl": "application/x-ndjson; charset=utf-8",
        "json": "application/json; charset=utf-8",
        "csv": "text/csv; charset=utf-8",
        "txt": "text/plain; charset=utf-8",
    }
    output_format = get_output_format_from_name(filename)
    return Response(file_path.read_text(encoding="utf-8", errors="replace"), mimetype=mimetype_by_format[output_format])


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=True, threaded=True)

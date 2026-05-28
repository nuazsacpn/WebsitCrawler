# Site Crawler

Project ini adalah web crawler berbasis Scrapy dengan tambahan UI berbasis Flask.
Melalui UI, kamu bisa mengisi URL target, allowed domain, batas jumlah halaman,
memilih format output, menjalankan crawler, membatalkan crawler yang sedang berjalan,
melihat preview hasil secara realtime, dan download hasil crawler.

## Struktur penting

```text
WebsitCrawler/
├── app.py                         # UI Flask + endpoint realtime/cancel
├── static/styles.css              # Styling UI
├── templates/index.html           # Halaman utama UI
├── crawling/                      # Project Scrapy
│   ├── scrapy.cfg
│   └── crawling/
│       ├── settings.py
│       ├── pipelines.py           # Writer multi-format realtime
│       └── spiders/site_crawler.py
├── output/                        # Hasil crawler dan log
└── requirements.txt
```

## Install dependency

Windows PowerShell:

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

macOS/Linux:

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

## Menjalankan UI

Dari folder root project:

```bash
python app.py
```

Lalu buka browser:

```text
http://127.0.0.1:5000
```

Di UI kamu bisa isi:

- **Start URL**: halaman awal yang akan di-crawl.
- **Allowed Domains**: domain yang diperbolehkan, bisa dipisahkan koma.
- **Max Pages**: batas maksimal halaman yang disimpan.
- **Output Format**: pilih `JSONL`, `JSON`, `CSV`, atau `TXT`.
- **Output File**: nama file hasil crawler. Ekstensi akan mengikuti pilihan Output Format.

Saat tombol **Jalankan Crawler** diklik, card **File Output** menampilkan animasi loading.
Crawler berjalan di background server, lalu preview akan bertambah otomatis setiap ada halaman baru yang berhasil disimpan.
Saat crawler sedang berjalan, tombol **Cancel** akan muncul. Jika diklik, proses Scrapy dihentikan dan data yang sudah masuk tetap tersimpan di file output.

## Menjalankan via command line

Masih bisa menjalankan Scrapy langsung seperti sebelumnya:

```bash
cd crawling
scrapy crawl site_crawler
```

Atau dengan parameter dinamis:

```bash
cd crawling
scrapy crawl site_crawler \
  -a start_url=https://www.bprnaribi.co.id/ \
  -a allowed_domains=bprnaribi.co.id \
  -a max_pages=50 \
  -a output_file=../output/crawler_output.csv \
  -a output_format=csv
```

## Output

Output crawler tersimpan di folder `output/` dalam format yang dipilih:

- `.jsonl`: satu JSON per baris.
- `.json`: array JSON.
- `.csv`: kolom `url` dan `content`.
- `.txt`: blok teks per halaman.

Contoh struktur data:

```json
{"url":"https://example.com/page","content":"Text hasil ekstraksi halaman"}
```

Jika dijalankan dari UI, log proses crawler juga disimpan di folder `output/`
dengan nama file `.log` sesuai nama output.

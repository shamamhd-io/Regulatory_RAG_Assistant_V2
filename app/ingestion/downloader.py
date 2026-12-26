from pathlib import Path
from urllib.parse import urljoin, urlparse
import hashlib
import logging

import requests
from bs4 import BeautifulSoup

BASE_DIR = Path(__file__).resolve().parents[2]
RAW_DIR = BASE_DIR / "data" / "raw"
RAW_DIR.mkdir(parents=True, exist_ok=True)

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X) AppleWebKit/537.36 Chrome/120.0 Safari/537.36"
}

logger = logging.getLogger(__name__)


def _safe_name(source, item_id, url):
    identity = f"{source}_{item_id}_{url}"
    digest = hashlib.sha256(identity.encode()).hexdigest()[:12]
    return f"{source}_{digest}"


def download_document(source, item_id, url):
    try:
        response = requests.get(url, headers=HEADERS, timeout=30)
        response.raise_for_status()

        content = response.content
        content_type = response.headers.get("Content-Type", "").lower()
        name = _safe_name(source, item_id, url)

        if content.startswith(b"%PDF-") or "application/pdf" in content_type:
            extension = ".pdf"
        else:
            soup = BeautifulSoup(content, "html.parser")

            pdf_link = None

            for anchor in soup.select("a[href]"):
                href = anchor.get("href", "").strip()
                absolute_url = urljoin(url, href)

                if ".pdf" in urlparse(absolute_url).path.lower():
                    pdf_link = absolute_url
                    break

            if pdf_link:
                pdf_response = requests.get(
                    pdf_link,
                    headers=HEADERS,
                    timeout=30,
                )
                pdf_response.raise_for_status()

                if pdf_response.content.startswith(b"%PDF-"):
                    content = pdf_response.content
                    extension = ".pdf"
                else:
                    extension = ".html"
            else:
                extension = ".html"

        destination = RAW_DIR / f"{name}{extension}"
        destination.write_bytes(content)

        logger.info("Downloaded %s document: %s", source, destination.name)
        return destination

    except requests.RequestException as exc:
        logger.warning("Download failed for %s: %s", url, exc)
        return None
    except Exception:
        logger.exception("Unexpected download error for %s", url)
        return None

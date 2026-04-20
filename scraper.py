"""
GEM Scraper v2 — Global Egyptian Museum Artifact Scraper
=========================================================
Scrapes the Global Egyptian Museum (https://globalegyptianmuseum.org)
and saves a clean JSON knowledge base (gem_artifacts.json).

WHAT WE DISCOVERED (real GEM HTML structure):
  Listing page:  <a href="detail.aspx?id=1"><img title="Tithoes" alt="BrA.1505.jpg" /></a>
  Detail page:   <a href="javascript:large('images%2fKMKG-MRAH%2fBrA.1505.jpg')">
                   <img src="images/KMKG-MRAH/_400/bra.1505.jpg" />
                 </a>

URL construction (no detail-page visit needed for most artifacts):
  thumbnail : https://globalegyptianmuseum.org/images/{museum}/_400/{filename_lower}
  full image: https://globalegyptianmuseum.org/images/{museum}/{filename_original}

We still visit detail pages to extract: museum code, period, material,
provenance, description — making the KB much richer for the LLM.

Usage:
    python scraper.py [--pages N] [--no-detail]

Requirements:
    pip install requests beautifulsoup4 lxml
"""

import json
import time
import logging
import argparse
import urllib.parse
import re
from pathlib import Path

import requests
from bs4 import BeautifulSoup

# ─── Configuration ─────────────────────────────────────────────────────────────
BASE_URL     = "https://globalegyptianmuseum.org"
SEARCH_URL   = f"{BASE_URL}/result.aspx?simpleSubmit=Search+Highlights"
TOTAL_PAGES  = 53
OUTPUT_FILE  = "gem_artifacts.json"

# Delays (seconds) — be polite, avoid bans
LIST_DELAY   = 1.2   # Between listing page requests
DETAIL_DELAY = 0.7   # Between detail page requests
TIMEOUT      = 25    # Request timeout
MAX_RETRIES  = 3     # Retries per URL

# ─── Logging ───────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger(__name__)

# ─── HTTP Session ──────────────────────────────────────────────────────────────
session = requests.Session()
session.headers.update({
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
    "Referer": BASE_URL + "/",
})


# ─── Helpers ───────────────────────────────────────────────────────────────────
def safe_get(url: str, retries: int = MAX_RETRIES) -> requests.Response | None:
    """HTTP GET with retries, exponential back-off, and full error handling."""
    for attempt in range(1, retries + 1):
        try:
            resp = session.get(url, timeout=TIMEOUT)
            resp.raise_for_status()
            return resp
        except requests.exceptions.HTTPError as exc:
            code = exc.response.status_code if exc.response else "?"
            log.warning(f"HTTP {code} for {url} (attempt {attempt}/{retries})")
        except requests.exceptions.ConnectionError:
            log.warning(f"Connection error for {url} (attempt {attempt}/{retries})")
        except requests.exceptions.Timeout:
            log.warning(f"Timeout for {url} (attempt {attempt}/{retries})")
        except requests.exceptions.RequestException as exc:
            log.error(f"Request error: {exc}")
            break
        if attempt < retries:
            time.sleep(LIST_DELAY * attempt)  # exponential back-off
    return None


def build_image_urls(alt_filename: str, img_src: str) -> tuple[str, str]:
    """
    Derive thumbnail and full-resolution image URLs from the listing-page img.

    alt_filename example: "BrA.1505.jpg"
    img_src example:      "images/KMKG-MRAH/_400/bra.1505.jpg"

    Full image URL pattern: images/{museum}/{original_case_filename}
    e.g. https://globalegyptianmuseum.org/images/KMKG-MRAH/BrA.1505.jpg
    """
    thumb_url = ""
    full_url  = ""

    if img_src:
        thumb_url = f"{BASE_URL}/{img_src.lstrip('/')}"

    if img_src and alt_filename:
        # Extract museum folder from src: "images/KMKG-MRAH/_400/..." → "KMKG-MRAH"
        parts = img_src.strip("/").split("/")
        if len(parts) >= 2:
            museum = parts[1]  # e.g. "KMKG-MRAH"
            full_url = f"{BASE_URL}/images/{museum}/{alt_filename}"

    return thumb_url, full_url


def extract_large_from_js(js_href: str) -> str:
    """
    Extract the full-res image path from a javascript:large('...') href.
    e.g. "javascript:large('images%2fKMKG-MRAH%2fBrA.1505.jpg')"
    → "https://globalegyptianmuseum.org/images/KMKG-MRAH/BrA.1505.jpg"
    """
    match = re.search(r"large\('([^']+)'\)", js_href)
    if match:
        decoded = urllib.parse.unquote(match.group(1))  # images/KMKG-MRAH/BrA.1505.jpg
        return f"{BASE_URL}/{decoded.lstrip('/')}"
    return ""


# ─── Listing Page Scraper ──────────────────────────────────────────────────────
def scrape_listing_page(page_num: int) -> list[dict]:
    """
    Scrape one listing page and return basic artifact records.
    Each record has: title, gem_id, detail_url, thumbnail_url, image_url
    """
    url = SEARCH_URL if page_num == 1 else f"{SEARCH_URL}&pag={page_num}"
    log.info(f"[Page {page_num:3d}/{TOTAL_PAGES}] {url}")

    resp = safe_get(url)
    if not resp:
        log.error(f"Failed to load page {page_num}")
        return []

    soup = BeautifulSoup(resp.text, "lxml")
    artifacts = []

    # GEM listing HTML structure (confirmed):
    #   <td><a href="detail.aspx?id=1">
    #         <img title="Tithoes" alt="BrA.1505.jpg" src="images/KMKG-MRAH/_400/bra.1505.jpg" />
    #       </a></td>
    for a_tag in soup.find_all("a", href=lambda h: h and h.startswith("detail.aspx?id=")):
        try:
            gem_id_match = re.search(r"id=(\d+)", a_tag["href"])
            gem_id = int(gem_id_match.group(1)) if gem_id_match else 0

            img = a_tag.find("img")
            if not img:
                continue

            title        = (img.get("title") or "").strip()
            alt_filename = (img.get("alt") or "").strip()   # e.g. "BrA.1505.jpg"
            img_src      = (img.get("src") or "").strip()   # e.g. "images/KMKG-MRAH/_400/bra.1505.jpg"

            if not title:
                title = alt_filename.replace(".jpg", "").replace("_", " ").strip()

            detail_url   = f"{BASE_URL}/detail.aspx?id={gem_id}"
            thumb_url, full_url = build_image_urls(alt_filename, img_src)

            artifacts.append({
                "gem_id":        gem_id,
                "title":         title,
                "detail_url":    detail_url,
                "thumbnail_url": thumb_url,
                "image_url":     full_url,
                # Enriched later by detail page visit:
                "museum":        "",
                "period":        "",
                "material":      "",
                "provenance":    "",
                "description":   "",
            })
        except Exception as exc:
            log.warning(f"Error parsing artifact link on page {page_num}: {exc}")

    log.info(f"           → {len(artifacts)} artifacts")
    return artifacts


# ─── Detail Page Enricher ──────────────────────────────────────────────────────
def enrich_from_detail(artifact: dict) -> dict:
    """
    Visit the artifact's detail page to extract:
    - High-res image URL (via javascript:large(...))
    - Museum, period, material, provenance, description

    Returns the artifact dict enriched in place.
    """
    url = artifact["detail_url"]
    resp = safe_get(url)
    if not resp:
        return artifact

    soup = BeautifulSoup(resp.text, "lxml")

    # ── 1. High-res image from javascript:large() ───────────────────────────
    for a in soup.find_all("a", href=True):
        if "large(" in a["href"]:
            large_url = extract_large_from_js(a["href"])
            if large_url:
                artifact["image_url"] = large_url
            break

    # ── 2. Fallback: img src in imgtable ────────────────────────────────────
    if not artifact["image_url"]:
        imgtable = soup.find("table", id="imgtable")
        if imgtable:
            img = imgtable.find("img", src=True)
            if img:
                src = img.get("src", "")
                alt = img.get("alt", "")
                _, full_url = build_image_urls(alt, src)
                if full_url:
                    artifact["image_url"] = full_url

    # ── 3. Metadata from table cells ─────────────────────────────────────────
    # GEM detail page uses <td> cells for metadata; they contain glossary links
    cells = [td.get_text(" ", strip=True) for td in soup.find_all("td")]

    # Museum is typically the first text cell (with a location keyword)
    location_keywords = ["museum", "cairo", "brussels", "berlin", "london",
                         "oxford", "paris", "leiden", "turin", "new york",
                         "boston", "chicago", "leiden", "vienna"]
    for cell in cells:
        cell_lower = cell.lower()
        if any(kw in cell_lower for kw in location_keywords) and len(cell) < 120:
            artifact["museum"] = cell
            break

    # Period keywords
    period_keywords = ["period", "dynasty", "kingdom", "ptolemaic", "roman",
                       "predynastic", "intermediate", "late", "new", "middle", "old"]
    for cell in cells:
        cell_lower = cell.lower()
        if any(kw in cell_lower for kw in period_keywords) and len(cell) < 80:
            artifact["period"] = cell
            break

    # Material keywords
    material_keywords = ["limestone", "granite", "wood", "bronze", "gold",
                         "silver", "faience", "pottery", "clay", "sandstone",
                         "quartzite", "schist", "basalt", "ivory", "linen",
                         "papyrus", "glass", "copper", "iron"]
    for cell in cells:
        cell_lower = cell.lower()
        if any(kw in cell_lower for kw in material_keywords) and len(cell) < 80:
            artifact["material"] = cell
            break

    # Description: look for the longest paragraph-like text
    paras = [p.get_text(" ", strip=True) for p in soup.find_all("p")]
    if paras:
        artifact["description"] = max(paras, key=len)[:500]

    return artifact


# ─── Main ───────────────────────────────────────────────────────────────────────
def main():
    parser = argparse.ArgumentParser(description="Global Egyptian Museum Scraper v2")
    parser.add_argument("--pages",     type=int, default=TOTAL_PAGES,
                        help=f"Number of listing pages to scrape (default: {TOTAL_PAGES})")
    parser.add_argument("--no-detail", action="store_true",
                        help="Skip detail page visits (faster, less metadata)")
    parser.add_argument("--resume",    action="store_true",
                        help="Resume from existing gem_artifacts.json")
    args = parser.parse_args()

    log.info("=" * 65)
    log.info("  GEM Scraper v2 — Global Egyptian Museum Knowledge Base Builder")
    log.info("=" * 65)

    import concurrent.futures

    # ── Phase 1: Collect all artifacts from listing pages ──────────────────
    all_artifacts: list[dict] = []
    existing_ids: set[int] = set()

    if args.resume and Path(OUTPUT_FILE).exists():
        with open(OUTPUT_FILE, "r", encoding="utf-8") as f:
            try:
                all_artifacts = json.load(f)
                existing_ids = {a["gem_id"] for a in all_artifacts}
                log.info(f"Resuming — {len(all_artifacts)} artifacts already in {OUTPUT_FILE}")
            except Exception:
                pass

    if not existing_ids:
        log.info(f"Fetching listing pages using ThreadPoolExecutor...")
        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as executor:
            futures = [executor.submit(scrape_listing_page, p) for p in range(1, args.pages + 1)]
            for future in concurrent.futures.as_completed(futures):
                all_artifacts.extend(future.result())

        # Deduplicate by gem_id
        seen: set[int] = set()
        unique: list[dict] = []
        for a in all_artifacts:
            if a["gem_id"] not in seen:
                seen.add(a["gem_id"])
                unique.append(a)
        all_artifacts = unique

        log.info(f"\n[Phase 1 ✓] {len(all_artifacts)} unique artifacts scraped from listings")

        # Quick save before detail pass
        with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
            json.dump(all_artifacts, f, ensure_ascii=False, indent=2)
        log.info(f"  Interim save → {OUTPUT_FILE}")

    # ── Phase 2: Enrich with detail page data ─────────────────────────────
    if not args.no_detail:
        to_enrich = [a for a in all_artifacts if not a.get("description")]
        log.info(f"\n[Phase 2] Enriching {len(to_enrich)} artifacts concurrently…")
        with concurrent.futures.ThreadPoolExecutor(max_workers=10) as executor:
            futures = [executor.submit(enrich_from_detail, a) for a in to_enrich]
            done_count = 0
            for future in concurrent.futures.as_completed(futures):
                done_count += 1
                if done_count % 50 == 0:
                    log.info(f"  Progress: {done_count}/{len(to_enrich)} ({done_count*100//len(to_enrich)}%)")
        log.info(f"[Phase 2 ✓] Enrichment complete")

    # ── Phase 3: Final save ─────────────────────────────────────────────────
    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(all_artifacts, f, ensure_ascii=False, indent=2)

    # Stats
    with_images = sum(1 for a in all_artifacts if a.get("image_url"))
    log.info(f"\n{'='*65}")
    log.info(f"  ✅ Done! Saved {len(all_artifacts)} artifacts → '{OUTPUT_FILE}'")
    log.info(f"  Images found: {with_images}/{len(all_artifacts)}")
    log.info(f"{'='*65}")


if __name__ == "__main__":
    main()

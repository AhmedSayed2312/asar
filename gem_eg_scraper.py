import requests
from bs4 import BeautifulSoup
import json
import time
import logging
import re
from typing import List, Dict, Any

# Configuration
BASE_URL = "https://gem.eg"
OUTPUT_FILE = "gem_eg_artifacts.json"

# Logging setup
logging.basicConfig(level=logging.INFO, format='%(asctime)s [%(levelname)s] %(message)s')
logger = logging.getLogger(__name__)

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": BASE_URL
}

# The list of URLs harvested by the browser subagent
ARTIFACT_URLS = [
    "https://gem.eg/en/collection/artefacts/anubis-on-a-chest",
    "https://gem.eg/en/collection/artefacts/canopic-chest",
    "https://gem.eg/en/collection/artefacts/canopic-coffinette",
    "https://gem.eg/en/collection/artefacts/canopic-coffinette-1",
    "https://gem.eg/en/collection/artefacts/canopic-coffinette-2",
    "https://gem.eg/en/collection/artefacts/canopic-coffinette-3",
    "https://gem.eg/en/collection/artefacts/canopic-shrine-on-a-sledge",
    "https://gem.eg/en/collection/artefacts/cow-head",
    "https://gem.eg/en/collection/artefacts/duck-head-earrings",
    "https://gem.eg/en/collection/artefacts/fancy-perfume-vase",
    "https://gem.eg/en/collection/artefacts/festival-earrings",
    "https://gem.eg/en/collection/artefacts/floral-hair-box",
    "https://gem.eg/en/collection/artefacts/golden-throne",
    "https://gem.eg/en/collection/artefacts/guardian-statue-with-khat-headdress",
    "https://gem.eg/en/collection/artefacts/guardian-statue-with-nemes-headcloth",
    "https://gem.eg/en/collection/artefacts/ivory-jewellery-box",
    "https://gem.eg/en/collection/artefacts/lion-shaped-perfume-jar",
    "https://gem.eg/en/collection/artefacts/lions-headrest",
    "https://gem.eg/en/collection/artefacts/lotus-cup",
    "https://gem.eg/en/collection/artefacts/model-of-tutankhamun-on-a-funerary-bed",
    "https://gem.eg/en/collection/artefacts/ostrich-hunt-fan",
    "https://gem.eg/en/collection/artefacts/outer-coffin",
    "https://gem.eg/en/collection/artefacts/ritual-carrying-box",
    "https://gem.eg/en/collection/artefacts/royal-diadem",
    "https://gem.eg/en/collection/artefacts/the-golden-burial-mask-of-tutankhamun"
]

def get_soup(url: str) -> BeautifulSoup | None:
    try:
        response = requests.get(url, headers=HEADERS, timeout=30)
        response.raise_for_status()
        return BeautifulSoup(response.text, 'html.parser')
    except Exception as e:
        logger.error(f"Error fetching {url}: {e}")
        return None

def scrape_artifact_details(artifact_url: str) -> Dict[str, Any] | None:
    logger.info(f"Scraping details for: {artifact_url}")
    soup = get_soup(artifact_url)
    if not soup:
        return None

    artifact: Dict[str, Any] = {
        "gem_id": 0, # To be assigned or matched
        "title": "",
        "detail_url": artifact_url,
        "thumbnail_url": "",
        "image_url": "",
        "museum": "Grand Egyptian Museum (GEM), Giza",
        "period": "",
        "material": "",
        "provenance": "",
        "description": "",
        "metadata": {},
        "technical_specs": {}
    }

    # Title
    title_tag = soup.find(["h1", "div"], class_=re.compile(r"header_title"))
    if not title_tag:
        title_tag = soup.find("h1")
    if title_tag:
        artifact["title"] = title_tag.text.strip()

    # Image
    img_container = soup.find("div", class_=re.compile(r"main_image_src"))
    if img_container:
        img_tag = img_container.find("img")
        if img_tag:
            artifact["image_url"] = img_tag.get("src")
            artifact["thumbnail_url"] = img_tag.get("src")
    
    # Metadata (GEM Number, Period, Dynasty, etc)
    items = soup.find_all("div", class_=re.compile(r"info_item___"))
    for item in items:
        label_div = item.find("div", class_=re.compile(r"info_item_label"))
        value_div = item.find("div", class_=re.compile(r"info_item_value"))
        if label_div and value_div:
            key = label_div.text.strip().lower()
            val = value_div.text.strip()
            artifact["metadata"][key] = val
            
            if "gem number" in key:
                try: artifact["gem_id"] = int(re.search(r"\d+", val).group())
                except: pass
            elif "period" in key:
                artifact["period"] = val
            elif "dynasty" in key:
                artifact["period"] = f"{artifact['period']} ({val})".strip(" ()")

    # Description
    desc_section = soup.find("div", class_=re.compile(r"description_text"))
    if desc_section:
        artifact["description"] = desc_section.get_text(" ", strip=True)

    # Technical Specs (Accordion)
    accordion_items = soup.find_all("div", class_=re.compile(r"accordion_item"))
    for item in accordion_items:
        header_div = item.find("div", class_=re.compile(r"accordion_header"))
        content_div = item.find("div", class_=re.compile(r"accordion_content"))
        if header_div and content_div:
            key = header_div.text.strip().lower()
            val = content_div.get_text(" ", strip=True)
            artifact["technical_specs"][key] = val
            
            if "material" in key:
                artifact["material"] = val
            elif "provenance" in key:
                artifact["provenance"] = val
        
    return artifact

def main():
    results = []
    for link in ARTIFACT_URLS:
        details = scrape_artifact_details(link)
        if details:
            results.append(details)
        time.sleep(2) # Be extra polite

    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)
    logger.info(f"Finished. Saved {len(results)} artifacts to {OUTPUT_FILE}")

if __name__ == "__main__":
    main()

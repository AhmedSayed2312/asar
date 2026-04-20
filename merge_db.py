import json
import logging
from pathlib import Path

logging.basicConfig(level=logging.INFO, format='%(asctime)s [%(levelname)s] %(message)s')
logger = logging.getLogger(__name__)

MAIN_DB = "/home/devuser/.n8n-files/gem_artifacts.json"
NEW_DATA = "/home/devuser/Desktop/asar/gem_eg_artifacts.json"
BACKUP_DB = "/home/devuser/.n8n-files/gem_artifacts.json.bak"

def merge_databases():
    if not Path(NEW_DATA).exists():
        logger.error(f"New data file {NEW_DATA} not found.")
        return

    # Load main DB
    with open(MAIN_DB, "r", encoding="utf-8") as f:
        main_data = json.load(f)
    
    # Load new data
    with open(NEW_DATA, "r", encoding="utf-8") as f:
        new_data = json.load(f)

    logger.info(f"Main DB size: {len(main_data)}")
    logger.info(f"New data size: {len(new_data)}")

    # Create a set of existing detail_urls to avoid duplicates
    existing_urls = {item.get("detail_url") for item in main_data}
    
    added_count = 0
    for item in new_data:
        if item.get("detail_url") not in existing_urls:
            # Match schema: gem_id, title, detail_url, thumbnail_url, image_url, museum, period, material, provenance, description
            # The new data has these plus 'metadata' and 'technical_specs'
            main_data.append(item)
            added_count += 1
        else:
            # Update existing if needed? For now, just skip to avoid duplicates
            pass

    logger.info(f"Added {added_count} new artifacts.")
    logger.info(f"New Main DB size: {len(main_data)}")

    # Backup existing
    Path(MAIN_DB).rename(BACKUP_DB)
    
    # Save back to main location
    with open(MAIN_DB, "w", encoding="utf-8") as f:
        json.dump(main_data, f, ensure_ascii=False, indent=2)
    
    logger.info(f"Merged database saved to {MAIN_DB}")

if __name__ == "__main__":
    merge_databases()

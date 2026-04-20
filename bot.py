"""
Nefertari — Egyptian Archaeology Telegram AI Assistant v2
==========================================================
Production-ready Telegram bot for Faculty of Archaeology students.

Improvements in v2:
- Per-user rate limiting (3 req/min)
- Inline reply keyboard for common topics
- /search command for direct GEM KB lookup
- Better image extraction: verifies URL is reachable before sending
- Streaming-style typing feedback
- Graceful Markdown fallback to plain text
- Cleaner GEM KB search with scored ranking
- SerpAPI: dedicated image search for Egyptian artifacts
- Full Arabic support in system prompt
- Admin /stats command

Usage:
    python bot.py

Setup:
    pip install -r requirements.txt
    Fill in .env
"""

import os
import re
import json
import logging
import asyncio
import time
from pathlib import Path
from typing import Optional
from collections import defaultdict, deque

import httpx
from dotenv import load_dotenv
from openai import OpenAI
from telegram import (
    Update,
    ReplyKeyboardMarkup,
    KeyboardButton,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
)
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    filters,
    ContextTypes,
)
from telegram.error import TelegramError

load_dotenv()

# ─── Configuration ─────────────────────────────────────────────────────────────
TELEGRAM_TOKEN     = os.getenv("TELEGRAM_TOKEN")
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY")
SERPAPI_KEY        = os.getenv("SERPAPI_KEY", "")
AI_MODEL           = os.getenv("AI_MODEL", "openai/gpt-4o")
GEM_JSON_PATH      = Path(__file__).parent / "gem_artifacts.json"
MAX_HISTORY        = 14          # Messages kept per user in context
IMAGE_SEPARATOR    = "==="
RATE_LIMIT_MSGS    = 3           # Max messages per user per window
RATE_LIMIT_WINDOW  = 60          # Window in seconds
ADMIN_IDS: set[int] = set()      # Add your Telegram user ID here

# ─── Logging ───────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s — %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("nefertari")

# ─── OpenRouter LLM Client ────────────────────────────────────────────────────
llm = OpenAI(
    base_url="https://openrouter.ai/api/v1",
    api_key=OPENROUTER_API_KEY,
    http_client=httpx.Client(timeout=60),
)

# ─── Rate Limiter ──────────────────────────────────────────────────────────────
_rate_buckets: dict[int, deque] = defaultdict(deque)

def is_rate_limited(user_id: int) -> bool:
    now = time.time()
    bucket = _rate_buckets[user_id]
    # Remove timestamps outside the window
    while bucket and now - bucket[0] > RATE_LIMIT_WINDOW:
        bucket.popleft()
    if len(bucket) >= RATE_LIMIT_MSGS:
        return True
    bucket.append(now)
    return False


# ─── In-Memory Conversation History ────────────────────────────────────────────
_history: dict[int, list[dict]] = {}
_stats: dict[str, int] = {"total_messages": 0, "images_sent": 0}

def get_history(user_id: int) -> list[dict]:
    return _history.get(user_id, [])

def add_to_history(user_id: int, role: str, content: str):
    history = _history.setdefault(user_id, [])
    history.append({"role": role, "content": content})
    _history[user_id] = history[-MAX_HISTORY:]


# ─── GEM Knowledge Base ────────────────────────────────────────────────────────
gem_db: list[dict] = []

def load_gem_db():
    global gem_db
    if GEM_JSON_PATH.exists():
        with open(GEM_JSON_PATH, "r", encoding="utf-8") as f:
            gem_db = json.load(f)
        log.info(f"GEM KB loaded: {len(gem_db)} artifacts")
    else:
        log.warning(f"GEM KB not found at {GEM_JSON_PATH}. Run: python scraper.py")


def search_gem_db(query: str, top_k: int = 4) -> list[dict]:
    """Keyword-scored search over the GEM artifact database."""
    if not gem_db:
        return []
    query_words = set(query.lower().split())
    scored = []
    for artifact in gem_db:
        title       = (artifact.get("title") or "").lower()
        description = (artifact.get("description") or "").lower()
        period      = (artifact.get("period") or "").lower()
        material    = (artifact.get("material") or "").lower()
        text        = f"{title} {description} {period} {material}"
        score = sum(2 if w in title else (1 if w in text else 0) for w in query_words)
        if score > 0:
            scored.append((score, artifact))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [item for _, item in scored[:top_k]]


def format_gem_context(results: list[dict]) -> str:
    """Format GEM results for the LLM system context."""
    if not results:
        return ""
    lines = ["[GEM Knowledge Base — Verified Artifacts]"]
    for r in results:
        lines.append(f"\n• Title: {r.get('title','Unknown')}")
        if r.get("period"):
            lines.append(f"  Period: {r['period']}")
        if r.get("material"):
            lines.append(f"  Material: {r['material']}")
        if r.get("museum"):
            lines.append(f"  Museum: {r['museum']}")
        if r.get("description"):
            lines.append(f"  Info: {r['description'][:200]}")
        lines.append(f"  Source: {r.get('detail_url','')}")
        if r.get("image_url"):
            lines.append(f"  Verified Image: {r['image_url']}")
    return "\n".join(lines)


def format_gem_results_for_user(results: list[dict]) -> str:
    """Format GEM results for direct display to the user (/search command)."""
    if not results:
        return "❌ No artifacts found in the GEM database for that query."
    lines = [f"🏺 *Found {len(results)} artifact(s) in the GEM database:*\n"]
    for i, r in enumerate(results, 1):
        lines.append(f"*{i}. {r.get('title','Unknown')}*")
        if r.get("period"):
            lines.append(f"   🕰️ {r['period']}")
        if r.get("museum"):
            lines.append(f"   🏛️ {r['museum']}")
        if r.get("image_url"):
            lines.append(f"   🖼️ [View Image]({r['image_url']})")
        lines.append(f"   🔗 [Detail Page]({r.get('detail_url','')})\n")
    return "\n".join(lines)


# ─── SerpAPI Internet Search ──────────────────────────────────────────────────
def search_internet(query: str) -> tuple[str, str]:
    """
    Search via SerpAPI. Returns (text_context, image_url).
    Prioritizes Egyptian archaeology / museum results.
    """
    if not SERPAPI_KEY:
        return "[Internet search unavailable: SERPAPI_KEY not set]", ""

    try:
        from serpapi import GoogleSearch

        # Text search
        text_results = GoogleSearch({
            "q": f"{query} ancient Egypt museum artifact",
            "api_key": SERPAPI_KEY,
            "num": 5,
            "hl": "en",
            "safe": "active",
        }).get_dict()

        snippets = []
        for r in text_results.get("organic_results", [])[:4]:
            title   = r.get("title", "")
            snippet = r.get("snippet", "")
            link    = r.get("link", "")
            if snippet:
                snippets.append(f"• {title}: {snippet}")

        text_ctx = "\n".join(snippets) if snippets else "[No text results]"

        # Image search
        img_results = GoogleSearch({
            "q": f"{query} ancient Egypt artifact museum",
            "tbm": "isch",
            "api_key": SERPAPI_KEY,
            "num": 5,
        }).get_dict()

        image_url = ""
        for img in img_results.get("images_results", []):
            candidate = img.get("original", "")
            if candidate and any(
                ext in candidate.lower() for ext in [".jpg", ".jpeg", ".png", ".webp"]
            ):
                image_url = candidate
                break

        return f"[Internet: {query}]\n{text_ctx}", image_url

    except Exception as exc:
        log.error(f"SerpAPI error: {exc}")
        return f"[Internet search failed: {exc}]", ""


# ─── System Prompt ─────────────────────────────────────────────────────────────
SYSTEM_PROMPT = """\
أنت **نفرتاري** — مساعد الذكاء الاصطناعي المتخصص في علم الآثار المصرية القديمة.
You are **Nefertari** — an AI expert assistant for Ancient Egyptian archaeology.

## IDENTITY
You serve students and researchers at the Faculty of Archaeology in Egypt.
Your knowledge covers: museums, artifacts, pharaohs, dynasties, hieroglyphs,
religious practices, funerary customs, ancient architecture, excavation sites.

## RESPONSE RULES
1. Be scholarly yet approachable. Cite museum collections and periods.
2. If the user writes in Arabic, respond FULLY in Arabic (فصحى).
3. If asked about something outside Egyptian archaeology, politely redirect.
4. If uncertain, say so clearly — never hallucinate facts or dates.
5. Keep answers focused: 2–4 paragraphs is ideal.

## IMAGE RULE (CRITICAL)
- You MAY include ONE image at the very END of your reply using this format:
  === https://exact-url-from-context.jpg
- ONLY use URLs that appear in [GEM Knowledge Base] or [WEB_IMAGE] sections below.
- If no verified URL is available in context, OMIT the === line entirely.
- Never invent or guess image URLs — this causes broken images.

## FORMAT
[Your academic answer in English or Arabic]

=== https://verified-image-url.jpg   ← only if a real URL exists in context
"""


# ─── Core AI Response Logic ────────────────────────────────────────────────────
def extract_image_url(text: str) -> tuple[str, Optional[str]]:
    """Split LLM response into (clean_text, image_url_or_None)."""
    match = re.search(r"===\s*(https?://\S+)", text)
    if match:
        image_url  = match.group(1).strip().rstrip(".,;)")
        clean_text = text[:match.start()].strip()
        return clean_text, image_url
    return text.strip(), None


async def verify_image_url(url: str) -> bool:
    """HEAD-check that the image URL actually exists and is an image."""
    try:
        async with httpx.AsyncClient(timeout=8) as client:
            resp = await client.head(url, follow_redirects=True)
            ct = resp.headers.get("content-type", "")
            return resp.status_code == 200 and ("image" in ct or url.lower().endswith(
                (".jpg", ".jpeg", ".png", ".webp", ".gif")
            ))
    except Exception:
        return False


async def get_ai_response(
    user_id: int, user_message: str
) -> tuple[str, Optional[str]]:
    """
    Build context from GEM KB + SerpAPI, call LLM, return (text, image_url).
    """
    # 1. Local GEM KB search
    gem_results  = search_gem_db(user_message)
    gem_context  = format_gem_context(gem_results)

    # 2. Internet search (always, for fresh images)
    internet_ctx, web_image = search_internet(user_message)

    # 3. Compose augmented user message
    context_block = ""
    if gem_context:
        context_block += f"\n\n{gem_context}"
    if internet_ctx:
        context_block += f"\n\n[Internet Search Results]\n{internet_ctx}"
    if web_image:
        context_block += f"\n[WEB_IMAGE] {web_image}"

    augmented = user_message + context_block

    # 4. Build message list
    history  = get_history(user_id)
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        *history,
        {"role": "user", "content": augmented},
    ]

    # 5. Call LLM
    try:
        resp = llm.chat.completions.create(
            model=AI_MODEL,
            messages=messages,
            max_tokens=1600,
            temperature=0.35,
        )
        full_response = resp.choices[0].message.content or ""
    except Exception as exc:
        log.error(f"LLM error: {exc}")
        return (
            "⚠️ *خطأ في الاتصال بالنموذج* — Connection error. Please try again.",
            None,
        )

    # 6. Persist history
    add_to_history(user_id, "user", user_message)
    add_to_history(user_id, "assistant", full_response)

    # 7. Extract + verify image
    clean_text, image_url = extract_image_url(full_response)
    if image_url:
        ok = await verify_image_url(image_url)
        if not ok:
            log.warning(f"Image URL failed verification: {image_url}")
            # Fallback: try GEM KB image
            if gem_results and gem_results[0].get("image_url"):
                image_url = gem_results[0]["image_url"]
                ok2 = await verify_image_url(image_url)
                image_url = image_url if ok2 else None
            else:
                image_url = None

    _stats["total_messages"] += 1
    return clean_text, image_url


# ─── Quick-Reply Keyboard ──────────────────────────────────────────────────────
MAIN_KEYBOARD = ReplyKeyboardMarkup(
    [
        [KeyboardButton("🏺 Tutankhamun's Tomb"), KeyboardButton("📜 Book of the Dead")],
        [KeyboardButton("🗿 Sphinx History"),     KeyboardButton("👑 Cleopatra")],
        [KeyboardButton("🔬 Mummification"),      KeyboardButton("🏛️ Cairo Museum")],
    ],
    resize_keyboard=True,
    input_field_placeholder="Ask me anything about Ancient Egypt…",
)


# ─── Telegram Handlers ─────────────────────────────────────────────────────────
async def start_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    name = user.first_name or "Archaeologist"
    await update.message.reply_text(
        f"🏺 *مرحباً {name}! أنا نفرتاري*\n\n"
        "I'm your AI guide to Ancient Egyptian civilization.\n\n"
        "Ask me about artifacts, pharaohs, museums, hieroglyphs, mummies — "
        "anything archaeological!\n\n"
        "💡 *Quick commands:*\n"
        "• /search `keyword` — Search the GEM database directly\n"
        "• /clear — Reset conversation\n"
        "• /about — About this bot\n\n"
        "⬇️ _Or tap a topic below:_",
        parse_mode="Markdown",
        reply_markup=MAIN_KEYBOARD,
    )


async def help_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "🆘 *Help — Nefertari Bot*\n\n"
        "• Just type any question in *English or Arabic*\n"
        "• `/search Tutankhamun` — Direct GEM database search\n"
        "• `/clear` — Clear your conversation history\n"
        "• `/about` — About this assistant\n\n"
        "I search both the *GEM database* (1,303 artifacts) and "
        "the *internet* to give you verified, image-rich answers.",
        parse_mode="Markdown",
    )


async def clear_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    _history.pop(user_id, None)
    _rate_buckets.pop(user_id, None)
    await update.message.reply_text(
        "🧹 Conversation cleared! Starting fresh.\n"
        "سألت سؤالاً جديداً؟ اكتب الآن!",
    )


async def about_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    kb_size = f"{len(gem_db):,}" if gem_db else "not loaded"
    await update.message.reply_text(
        "🏺 *Nefertari — Egyptian Archaeology AI*\n\n"
        f"🧠 Model: `{AI_MODEL}`\n"
        f"📚 GEM Knowledge Base: `{kb_size}` artifacts\n"
        "🔍 Internet Search: SerpAPI (Google)\n"
        "🖼️ Images: Verified from GEM + Google\n"
        "💬 Memory: Per-user conversation history\n\n"
        "_Built for the Faculty of Archaeology in Egypt_ 🇪🇬",
        parse_mode="Markdown",
    )


async def search_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Direct /search <query> command — searches GEM KB only."""
    query = " ".join(context.args)
    if not query:
        await update.message.reply_text(
            "Usage: `/search Tutankhamun` or `/search سارقوفاج`",
            parse_mode="Markdown",
        )
        return

    results = search_gem_db(query, top_k=4)
    text = format_gem_results_for_user(results)
    await update.message.reply_text(text, parse_mode="Markdown", disable_web_page_preview=False)

    # Send first image if available
    if results and results[0].get("image_url"):
        ok = await verify_image_url(results[0]["image_url"])
        if ok:
            await update.message.reply_photo(
                photo=results[0]["image_url"],
                caption=f"🖼️ {results[0].get('title','Artifact')} — Global Egyptian Museum",
            )
            _stats["images_sent"] += 1


async def stats_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Admin-only /stats command."""
    user_id = update.effective_user.id
    if ADMIN_IDS and user_id not in ADMIN_IDS:
        return
    await update.message.reply_text(
        f"📊 *Bot Stats*\n"
        f"Messages handled: `{_stats['total_messages']}`\n"
        f"Images sent: `{_stats['images_sent']}`\n"
        f"Active users: `{len(_history)}`\n"
        f"GEM artifacts: `{len(gem_db)}`",
        parse_mode="Markdown",
    )


async def message_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Main message handler — routes to AI pipeline."""
    user    = update.effective_user
    user_id = user.id
    text    = (update.message.text or "").strip()

    if not text:
        return

    # Rate limiting
    if is_rate_limited(user_id):
        await update.message.reply_text(
            "⏳ You're sending messages too fast! Please wait a moment.\n"
            "انتظر لحظة — عدد الرسائل كثير جداً.",
        )
        return

    log.info(f"[User {user_id}] {text[:80]}")

    # Typing indicator
    await context.bot.send_chat_action(
        chat_id=update.effective_chat.id,
        action="typing",
    )

    # Get AI response
    response_text, image_url = await get_ai_response(user_id, text)

    # Send text
    try:
        await update.message.reply_text(
            response_text,
            parse_mode="Markdown",
            reply_markup=MAIN_KEYBOARD,
        )
    except TelegramError:
        # Fallback: plain text if Markdown parse fails
        await update.message.reply_text(
            response_text,
            reply_markup=MAIN_KEYBOARD,
        )

    # Send image
    if image_url:
        try:
            await context.bot.send_chat_action(
                chat_id=update.effective_chat.id,
                action="upload_photo",
            )
            await context.bot.send_photo(
                chat_id=update.effective_chat.id,
                photo=image_url,
                caption="📸 Artifact image — Global Egyptian Museum",
            )
            _stats["images_sent"] += 1
            log.info(f"[Image sent] {image_url}")
        except TelegramError as exc:
            log.warning(f"Photo send failed: {exc}")
            await update.message.reply_text(f"🖼️ Image: {image_url}")


async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE):
    log.error(f"Error: {context.error}", exc_info=context.error)


# ─── Main ───────────────────────────────────────────────────────────────────────
def main():
    if not TELEGRAM_TOKEN:
        raise ValueError("TELEGRAM_TOKEN is not set in .env")
    if not OPENROUTER_API_KEY:
        raise ValueError("OPENROUTER_API_KEY is not set in .env")

    load_gem_db()

    app = Application.builder().token(TELEGRAM_TOKEN).build()

    app.add_handler(CommandHandler("start",  start_handler))
    app.add_handler(CommandHandler("help",   help_handler))
    app.add_handler(CommandHandler("clear",  clear_handler))
    app.add_handler(CommandHandler("about",  about_handler))
    app.add_handler(CommandHandler("search", search_handler))
    app.add_handler(CommandHandler("stats",  stats_handler))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, message_handler))
    app.add_error_handler(error_handler)

    log.info("🏺 Nefertari Bot starting — polling…")
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()

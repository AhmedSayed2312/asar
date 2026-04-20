# 🏺 Nefertari — Egyptian Archaeology Telegram AI Assistant

An AI-powered Telegram bot for archaeology students at the Faculty of Archaeology in Egypt. Named after Queen Nefertari, it provides academically rigorous answers about Egyptian artifacts, museums, and history — complete with verified artifact images.

---

## 📁 Project Structure

```
asar/
├── scraper.py          # GEM website scraper → gem_artifacts.json
├── bot.py              # Telegram bot (main application)
├── gem_artifacts.json  # Generated knowledge base (after running scraper)
├── .env                # API credentials
├── requirements.txt    # Python dependencies
└── README.md           # This file
```

---

## ⚙️ Setup & Installation

### 1. Install Dependencies
```bash
pip install -r requirements.txt
```

### 2. Configure Environment
Edit `.env` and fill in your API keys:
```env
TELEGRAM_TOKEN=your_token
OPENROUTER_API_KEY=your_openrouter_key
SERPAPI_KEY=your_serpapi_key        # Get free key at serpapi.com
DATABASE_URL=postgresql://...       # Optional: for persistent memory
```

### 3. Build the Knowledge Base (Run Once)
```bash
python scraper.py
```
This scrapes all 53 pages of the Global Egyptian Museum, visiting each artifact's detail page to extract high-resolution images. Saves `gem_artifacts.json`. **Takes ~30–45 minutes to run respectfully.**

If you have not run the scraper yet, keep a placeholder file so the n8n workflow can boot:
```bash
echo "[]" > gem_artifacts.json
```

### 4. Launch the Bot
```bash
python bot.py
```

---

## 🛠️ How It Works

```
User Message
    │
    ├──► Search gem_artifacts.json (local KB, fast, exact)
    │
    ├──► SerpAPI internet search (for unknown topics / images)
    │
    └──► GPT-4o (OpenRouter) — with context from both sources
              │
              ├──► Text response (sent as Telegram text message)
              └──► Image URL after "===" (sent as Telegram photo)
```

### Image Rule
The LLM is strictly instructed to append **only verified image URLs** at the end of its response using this format:
```
=== https://globalegyptianmuseum.org/images/artifact.jpg
```
The bot extracts the URL via regex and sends it via `send_photo`. If no verified URL exists, the separator is omitted entirely — **zero hallucinated URLs**.

---

## 🔗 n8n Integration Architecture

> **How to connect this JSON knowledge base to your n8n AI Agent instead of relying on SerpAPI alone.**

### Option A: HTTP Request Node → Read JSON File (Simplest)

1. **Webhook trigger** receives the user's Telegram message.
2. **Read Binary File node** reads `gem_artifacts.json` from disk.
3. **Code node** (JavaScript) filters artifacts by keyword:
   ```javascript
   const query = $input.first().json.query.toLowerCase();
   const db = JSON.parse($('Read Binary File').first().binary.data.toString());
   return db.filter(a => a.title.toLowerCase().includes(query)).slice(0, 3);
   ```
4. **AI Agent node** receives filtered results as tool output context.
5. **Code node** extracts `=== URL` from LLM response with regex:
   ```javascript
   const text = $input.first().json.response;
   const match = text.match(/===\s*(https?:\/\/\S+)/);
   return { text: text.split('===')[0].trim(), imageUrl: match ? match[1] : null };
   ```
6. **Telegram: Send Message node** → sends text.
7. **IF node** (imageUrl not empty) → **Telegram: Send Photo node**.

### Option D: Claude + Gemini Memory (Current n8n Workflow)

The shipped `nefertari-bot.workflow.ts` now includes:
- **OpenRouter model set to Claude** (`anthropic/claude-3.7-sonnet`)
- **Gemini memory ingestion** from:
  - `/home/devuser/.gemini/antigravity/brain/47754fa2-3db7-4771-b036-668cd4dfb7ed/task.md`
  - `/home/devuser/.gemini/antigravity/brain/47754fa2-3db7-4771-b036-668cd4dfb7ed/walkthrough.md`
- **Improved bilingual retrieval scoring** (Arabic + English token cleanup)
- **Safer image URL extraction** and fallback response text when generation is empty

### Option B: PostgreSQL Tool (Recommended for Scale)

1. **Run `scraper.py`** and import `gem_artifacts.json` into PostgreSQL:
   ```bash
   psql -c "CREATE TABLE artifacts (id SERIAL, title TEXT, detail_url TEXT, image_url TEXT);"
   # Use pgfutter or a Python script to import the JSON
   ```
2. In n8n, add a **PostgreSQL Tool** to your AI Agent with a prompt like:
   > *"You can query the artifacts table. Use: SELECT * FROM artifacts WHERE title ILIKE '%{query}%' LIMIT 3;"*
3. The Agent automatically queries the DB when it needs artifact info — fully dynamic, no manual filtering.

### Option C: n8n Vector Store (Best for Semantic Search)

1. Use n8n's **Embeddings + Pinecone/Supabase Vector Store** nodes.
2. Embed all artifact titles/descriptions at startup.
3. The AI Agent uses semantic similarity search, finding artifacts even when the user's wording doesn't exactly match the title.

> **Our recommendation:** Start with **Option A** for simplicity, migrate to **Option B** once you have 1000+ artifacts.

---

## 🤖 Bot Commands

| Command | Description |
|---------|-------------|
| `/start` | Welcome message |
| `/help` | Show available commands |
| `/clear` | Clear your conversation history |
| `/about` | About Nefertari |

---

## 🔒 Security Notes

- Keep your `.env` file private — never commit it to git.
- Add `.env` to `.gitignore`.
- SerpAPI free tier: 100 searches/month. Upgrade for production.
- OpenRouter bills per token — monitor usage at openrouter.ai/dashboard.

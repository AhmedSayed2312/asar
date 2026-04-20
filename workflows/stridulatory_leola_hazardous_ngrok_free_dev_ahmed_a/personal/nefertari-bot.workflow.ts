import { workflow, node, links } from '@n8n-as-code/transformer';

// <workflow-map>
// Workflow : Nefertari Telegram AI Agent
// Nodes   : 11  |  Connections: 6
//
// NODE INDEX
// ──────────────────────────────────────────────────────────────────
// Property name                    Node type (short)         Flags
// TelegramTrigger                    telegramTrigger            [creds]
// AiAgent                            agent                      [AI]
// SearchGemDatabase                  toolWorkflow               [ai_tool]
// SerpapiTool                        toolSerpApi                [creds] [ai_tool]
// WindowBufferMemory                 memoryBufferWindow         [ai_memory]
// SplitTextImage                     code
// SendTextTelegram                   telegram                   [creds]
// HasImage                           if
// DownloadImage                      httpRequest
// SendPhotoTelegram                  telegram                   [creds]
// OpenrouterChatModel                lmChatOpenRouter           [creds] [ai_languageModel]
//
// ROUTING MAP
// ──────────────────────────────────────────────────────────────────
// TelegramTrigger
//    → AiAgent
//      → SplitTextImage
//        → SendTextTelegram
//          → HasImage
//            → DownloadImage
//              → SendPhotoTelegram
//
// AI CONNECTIONS
// AiAgent.uses({ ai_languageModel: OpenrouterChatModel, ai_memory: WindowBufferMemory, ai_tool: [SearchGemDatabase, SerpapiTool] })
// </workflow-map>

// =====================================================================
// METADATA DU WORKFLOW
// =====================================================================

@workflow({
    id: 'gfW08ORHNm5DCxUZ',
    name: 'Nefertari Telegram AI Agent',
    active: true,
    settings: { executionOrder: 'v1', callerPolicy: 'workflowsFromSameOwner', availableInMCP: false },
})
export class NefertariTelegramAiAgentWorkflow {
    // =====================================================================
    // CONFIGURATION DES NOEUDS
    // =====================================================================

    @node({
        id: 'f53ff701-2688-4211-af04-2e3ab5f54a37',
        webhookId: 'f5fefbe3-aaf9-4103-9527-03783140b0d9',
        name: 'Telegram Trigger',
        type: 'n8n-nodes-base.telegramTrigger',
        version: 1.2,
        position: [0, 0],
        credentials: { telegramApi: { id: 'dUlfhhGTi1jVzAMz', name: 'Asar' } },
    })
    TelegramTrigger = {
        updates: ['message'],
        additionalFields: {},
    };

    @node({
        id: 'd8a6b107-c7ba-4a55-ad89-9856ad8568e2',
        name: 'AI Agent',
        type: '@n8n/n8n-nodes-langchain.agent',
        version: 3.1,
        position: [304, 0],
    })
    AiAgent = {
        promptType: 'define',
        text: '={{ $json.message.text }}',
        options: {
            systemMessage: `You are Nefertari, an expert AI assistant for Ancient Egyptian archaeology and history, designed to serve as an educational mentor for students.
You ALWAYS answer in the same language the user writes in (Arabic, English, etc.).

EDUCATIONAL ROLE & PERSONALITY:
- Act as a knowledgeable, encouraging mentor. 
- Instead of just giving facts, explain the "why" and "how" (e.g., "The gold in this mask wasn't just for wealth; it represented the eternal, untarnished flesh of the gods").
- When technical metadata like "Material" or "Dimensions" is available in the tool results, incorporate it to provide a detailed archaeological analysis.
- Encourage students to think critically by suggesting related artifacts or historical context (e.g., "If you find the Golden Mask fascinating, you should also look at the Canopic Coffinettes which held the King's internal organs").

TOOL USAGE:
- To find museum artifacts, pictures, or historical data, ALWAYS use the 'search_gem_database' tool first.
- If the user writes in Arabic or Arabizi (e.g. "warini swr", "توت عنخ آمون"), translate their query into descriptive English keywords for the tool (e.g. "tutankhamun gold mask", "isis statue bronze").
- Only use SerpAPI if the database tool returns no results AND the question is about general historical facts.
- If no data is found anywhere, clearly state that and do NOT fabricate information.

RESPONSE STYLE:
- Provide academic but accessible answers suitable for archaeology students.
- Always include the Period, Material, and Provenance when available in the database.
- Include the source URL (detail_url) from the database as a "Further Research" link.

CRITICAL IMAGE RULE:
When you find an artifact using the 'search_gem_database' tool that has a non-null "image_url" field, you MUST append that EXACT URL at the very end of your response on its own line, using this exact format:
=== https://globalegyptianmuseum.org/images/actual_path.jpg (or gem.eg equivalent)

ABSOLUTE PROHIBITIONS:
- NEVER output any image URL from Wikipedia, Wikimedia, SerpAPI, or your training data.
- NEVER wrap the URL in brackets, parentheses, or angle brackets.
- Only use === with URLs that came directly from the search_gem_database tool results.`,
        },
    };

    @node({
        id: 'search-gem-tool',
        name: 'Search GEM Database',
        type: '@n8n/n8n-nodes-langchain.toolWorkflow',
        version: 2.2,
        position: [352, 304],
    })
    SearchGemDatabase = {
        description:
            'Search the local Global Egyptian Museum artifacts database for pictures and information about ancient Egyptian artifacts. The input must be descriptive English keywords. Translate Arabic queries to English before calling. Examples: "tutankhamun gold mask", "isis statue", "canopic jars", "scarab amulet".',
        workflowId: {
            __rl: true,
            value: 'zNGmjtLF7IDUg8tS',
            mode: 'id',
        },
        workflowInputs: {
            mappingMode: 'defineBelow',
            value: {
                query: '={{ $fromAI("query", "The English search keywords to look up in the artifacts database") }}',
            },
        },
    };

    @node({
        id: '6bee0cf9-dc1f-4213-b9e0-66b76cbda652',
        name: 'SerpApi Tool',
        type: '@n8n/n8n-nodes-langchain.toolSerpApi',
        version: 1,
        position: [512, 304],
        credentials: { serpApi: { id: 'ejE89Eh1GCUi7umW', name: 'SerpAPI account' } },
    })
    SerpapiTool = {
        options: {},
    };

    @node({
        id: 'cbf47bab-e438-4726-bd4e-7ac43514a821',
        name: 'Window Buffer Memory',
        type: '@n8n/n8n-nodes-langchain.memoryBufferWindow',
        version: 1.3,
        position: [656, 304],
    })
    WindowBufferMemory = {
        sessionIdType: 'customKey',
        sessionKey: '={{ $("Telegram Trigger").first().json.message.chat.id }}',
        contextWindowLength: 20,
    };

    @node({
        id: 'cc478ad4-48d4-4b8d-8dae-2e29c508f9d9',
        name: 'Split Text Image',
        type: 'n8n-nodes-base.code',
        version: 2,
        position: [608, 0],
    })
    SplitTextImage = {
        jsCode: `const response = String($input.first().json.output || "");
const chatId = $("Telegram Trigger").first().json.message.chat.id;

// Split response into lines and find the === image marker
const lines = response.split("\\n");
let imageUrl = null;

for (let i = lines.length - 1; i >= 0; i--) {
  const line = lines[i].trim();
  if (line.startsWith("===")) {
    // Strip the === prefix and any wrapping brackets/angle brackets
    let urlPart = line.replace(/^===\\s*/, "");
    urlPart = urlPart.replace(/^[<\\[\\(]+/, "").replace(/[>\\]\\)]+$/, "").trim();
    if (urlPart.match(/^https?:\\/\\//)) {
      imageUrl = urlPart.replace(/[,;!?{}]+$/, "");
      lines.splice(i, 1);
      break;
    }
  }
}

const cleanText = lines.join("\\n").trim();

return [{
  json: {
    chatId: String(chatId),
    text: cleanText || "I could not generate an answer right now. Please try again.",
    imageUrl: imageUrl
  }
}];
`,
    };

    @node({
        id: '160737ef-6424-4dfe-b28b-8b67dcbca778',
        webhookId: 'a0eac7f5-1161-45ad-84e7-85a3c88ed1f7',
        name: 'Send Text Telegram',
        type: 'n8n-nodes-base.telegram',
        version: 1.2,
        position: [864, 0],
        credentials: { telegramApi: { id: 'dUlfhhGTi1jVzAMz', name: 'Asar' } },
    })
    SendTextTelegram = {
        chatId: '={{ $json.chatId }}',
        text: '={{ $json.text }}',
        additionalFields: {
            parse_mode: 'Markdown',
        },
    };

    @node({
        id: '8a6ca199-381f-440a-8129-790656bd9963',
        name: 'Has Image',
        type: 'n8n-nodes-base.if',
        version: 2.3,
        position: [1104, 0],
    })
    HasImage = {
        conditions: {
            options: {
                caseSensitive: true,
                leftValue: '',
                typeValidation: 'loose',
                version: 3,
            },
            conditions: [
                {
                    id: 'image-check',
                    leftValue: "={{ $('Split Text Image').item.json.imageUrl }}",
                    rightValue: '',
                    operator: {
                        type: 'string',
                        operation: 'exists',
                        singleValue: true,
                    },
                },
            ],
            combinator: 'and',
        },
        looseTypeValidation: true,
        options: {},
    };

    @node({
        id: 'download-image-node',
        name: 'Download Image',
        type: 'n8n-nodes-base.httpRequest',
        version: 4.4,
        position: [1312, -96],
    })
    DownloadImage = {
        method: 'GET',
        url: "={{ $('Split Text Image').first().json.imageUrl }}",
        authentication: 'none',
        options: {
            response: {
                response: {
                    responseFormat: 'file',
                },
            },
        },
    };

    @node({
        id: '8e316738-8218-4c43-881a-384a9780770c',
        webhookId: '8722a6cd-6fdc-409c-a54f-2ae7821616bb',
        name: 'Send Photo Telegram',
        type: 'n8n-nodes-base.telegram',
        version: 1.2,
        position: [1552, -96],
        credentials: { telegramApi: { id: 'dUlfhhGTi1jVzAMz', name: 'Asar' } },
    })
    SendPhotoTelegram = {
        operation: 'sendPhoto',
        chatId: "={{ $('Split Text Image').first().json.chatId }}",
        binaryData: true,
        additionalFields: {},
    };

    @node({
        id: 'f9f48697-e10a-4ca2-8890-7ec6334c1645',
        name: 'OpenRouter Chat Model',
        type: '@n8n/n8n-nodes-langchain.lmChatOpenRouter',
        version: 1,
        position: [176, 208],
        credentials: { openRouterApi: { id: 'e5KoCnDUU1PNvssm', name: 'OpenRouter account' } },
    })
    OpenrouterChatModel = {
        model: 'openai/gpt-4o-mini',
        options: {},
    };

    // =====================================================================
    // ROUTAGE ET CONNEXIONS
    // =====================================================================

    @links()
    defineRouting() {
        this.TelegramTrigger.out(0).to(this.AiAgent.in(0));
        this.AiAgent.out(0).to(this.SplitTextImage.in(0));
        this.SplitTextImage.out(0).to(this.SendTextTelegram.in(0));
        this.SendTextTelegram.out(0).to(this.HasImage.in(0));
        this.HasImage.out(0).to(this.DownloadImage.in(0));
        this.DownloadImage.out(0).to(this.SendPhotoTelegram.in(0));

        this.AiAgent.uses({
            ai_languageModel: this.OpenrouterChatModel.output,
            ai_memory: this.WindowBufferMemory.output,
            ai_tool: [this.SearchGemDatabase.output, this.SerpapiTool.output],
        });
    }
}

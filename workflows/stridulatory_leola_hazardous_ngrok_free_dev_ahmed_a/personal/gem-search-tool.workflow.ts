import { workflow, node, links } from '@n8n-as-code/transformer';

// <workflow-map>
// Workflow : GEM Database Search Tool
// Nodes   : 3  |  Connections: 2
//
// NODE INDEX
// ──────────────────────────────────────────────────────────────────
// Property name                    Node type (short)         Flags
// ExecuteWorkflowTrigger             executeWorkflowTrigger
// ReadGemDatabase                    readBinaryFile
// ExecuteSearch                      code
//
// ROUTING MAP
// ──────────────────────────────────────────────────────────────────
// ExecuteWorkflowTrigger
//    → ReadGemDatabase
//      → ExecuteSearch
// </workflow-map>

// =====================================================================
// METADATA DU WORKFLOW
// =====================================================================

@workflow({
    id: 'zNGmjtLF7IDUg8tS',
    name: 'GEM Database Search Tool',
    active: false,
    settings: { executionOrder: 'v1', callerPolicy: 'workflowsFromSameOwner', availableInMCP: false },
})
export class GemDatabaseSearchToolWorkflow {
    // =====================================================================
    // CONFIGURATION DES NOEUDS
    // =====================================================================

    @node({
        id: '2317a16f-896f-4e3c-93b9-a6c07488b294',
        name: 'Execute Workflow Trigger',
        type: 'n8n-nodes-base.executeWorkflowTrigger',
        version: 1.1,
        position: [0, 0],
    })
    ExecuteWorkflowTrigger = {
        inputSource: 'workflowInputs',
        workflowInputs: {
            values: [
                {
                    name: 'query',
                    type: 'string',
                },
            ],
        },
    };

    @node({
        id: '0a414b51-b040-4613-a0a1-ae480203b737',
        name: 'Read GEM Database',
        type: 'n8n-nodes-base.readBinaryFile',
        version: 1,
        position: [200, 0],
    })
    ReadGemDatabase = {
        filePath: '/home/devuser/.n8n-files/gem_artifacts.json',
        dataPropertyName: 'data',
    };

    @node({
        id: '9623cb0e-62d7-4bcd-813a-863286daa372',
        name: 'Execute Search',
        type: 'n8n-nodes-base.code',
        version: 2,
        position: [400, 0],
    })
    ExecuteSearch = {
        mode: 'runOnceForAllItems',
        language: 'javaScript',
        jsCode: `// Read the GEM database from binary
const binaryData = await this.helpers.getBinaryDataBuffer(0, 'data');
const db = JSON.parse(binaryData.toString('utf8'));

// Get the query from the trigger input
const query = $input.first().json.query || '';

// Normalize text for matching
const normalize = (val) => String(val || "").toLowerCase().replace(/[^a-z0-9\\s]/gi, " ").replace(/\\s+/g, " ").trim();
const tokens = normalize(query).split(' ').filter(t => t.length > 2);

if (tokens.length === 0) {
  return [{ json: { result: "No search query provided." } }];
}

const scored = [];
for (const artifact of db) {
  const title = normalize(artifact.title);
  const desc = normalize(artifact.description || "");

  let score = 0;
  for (const token of tokens) {
    if (title.includes(token)) score += 4;
    if (desc.includes(token)) score += 2;
  }
  if (score > 0) scored.push({ score, artifact });
}

scored.sort((a, b) => b.score - a.score);
const top = scored.slice(0, 5).map(x => ({
  title: x.artifact.title,
  period: x.artifact.period || "Unknown period",
  material: x.artifact.material || "Unknown material",
  description: (x.artifact.description || "").substring(0, 200),
  image_url: x.artifact.image_url || null,
  detail_url: x.artifact.detail_url || null,
  source: "Global Egyptian Museum Database"
}));

if (top.length === 0) {
  return [{ json: { result: "No artifacts found matching: " + query } }];
}
return [{ json: { result: JSON.stringify(top, null, 2) } }];
`,
    };

    // =====================================================================
    // ROUTAGE ET CONNEXIONS
    // =====================================================================

    @links()
    defineRouting() {
        this.ExecuteWorkflowTrigger.out(0).to(this.ReadGemDatabase.in(0));
        this.ReadGemDatabase.out(0).to(this.ExecuteSearch.in(0));
    }
}

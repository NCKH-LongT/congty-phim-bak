"""Public model metadata. Credentials exist only in company connections."""
import hashlib
from ai_neo.model_catalog import PRESETS
from ai_neo.model_pricing import reference_pricing

SCHEMA = '''
CREATE TABLE IF NOT EXISTS model_catalog (
 id TEXT PRIMARY KEY, provider TEXT NOT NULL, name TEXT NOT NULL,
 base_url TEXT NOT NULL, model_name TEXT NOT NULL, modality TEXT NOT NULL,
 note TEXT NOT NULL DEFAULT '', requires_key INTEGER NOT NULL DEFAULT 1,
 key_url TEXT NOT NULL DEFAULT '',
 input_cost REAL NOT NULL DEFAULT 0, output_cost REAL NOT NULL DEFAULT 0,
 pricing_confirmed INTEGER NOT NULL DEFAULT 0, image_unit_cost REAL,
 source TEXT NOT NULL DEFAULT '', checked_at TEXT NOT NULL DEFAULT '',
 available INTEGER NOT NULL DEFAULT 1, version INTEGER NOT NULL DEFAULT 1,
 UNIQUE(base_url,model_name,modality)
);
CREATE TABLE IF NOT EXISTS company_model_rollouts (
 company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
 rollout TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 PRIMARY KEY(company_id,rollout)
);
'''

KEY_GUIDES = {
    'Gemini': 'https://ai.google.dev/gemini-api/docs/api-key',
    'Grok': 'https://docs.x.ai/developers/quickstart',
    'Groq': 'https://console.groq.com/docs/quickstart',
    'OpenRouter': 'https://openrouter.ai/settings/keys',
}


def catalog_id(endpoint, model, modality):
    return hashlib.sha256(f'{endpoint.rstrip("/")}\n{model}\n{modality}'.encode()).hexdigest()[:24]


def initialize(c, add_column):
    c.executescript(SCHEMA)
    add_column('model_catalog', 'key_url', "TEXT NOT NULL DEFAULT ''")
    add_column('model_connections', 'enabled', 'INTEGER NOT NULL DEFAULT 1')
    add_column('model_connections', 'catalog_id', 'TEXT')
    for provider, name, endpoint, model, modality, secret, note in PRESETS:
        price = reference_pricing(endpoint,model,modality) or {}
        c.execute('''INSERT OR IGNORE INTO model_catalog
            (id,provider,name,base_url,model_name,modality,note,requires_key,key_url,input_cost,output_cost,
             pricing_confirmed,source,checked_at,image_unit_cost) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
            (catalog_id(endpoint,model,modality),provider,name,endpoint,model,modality,note,bool(secret),
             KEY_GUIDES.get(provider, ''),price.get('input_cost',0),price.get('output_cost',0),bool(price) or not secret,
             price.get('source',''),price.get('checked_at',''),.05 if model=='gemini-3.1-flash-lite-image' else None))
    for provider, url in KEY_GUIDES.items():
        c.execute("UPDATE model_catalog SET key_url=? WHERE provider=? AND key_url='' AND source<>'catalog_manual'", (url, provider))

    # A user account cannot consume server-owned provider credentials implicitly.
    c.execute("""UPDATE model_connections SET enabled=CASE WHEN api_key='' THEN 0 ELSE enabled END,secret_env=''
        WHERE secret_env<>'' AND company_id IN
        (SELECT c.id FROM companies c JOIN users u ON u.id=c.owner_id WHERE u.role<>'admin')""")

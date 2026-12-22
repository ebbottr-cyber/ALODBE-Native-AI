-- V1.2.x (şema 3) -> V2.0.0 (şema 4): Commerce Hunter. Yalnızca yeni tablolar; mevcut tablolara dokunulmaz.
CREATE TABLE IF NOT EXISTS commerce_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS commerce_sources (
    id TEXT PRIMARY KEY, consent INTEGER NOT NULL DEFAULT 0, consent_at REAL,
    status TEXT NOT NULL DEFAULT 'denenmedi', detail TEXT NOT NULL DEFAULT '', http_code INTEGER,
    last_try REAL, last_ok REAL, next_allowed REAL NOT NULL DEFAULT 0, ok_count INTEGER NOT NULL DEFAULT 0,
    fail_count INTEGER NOT NULL DEFAULT 0, day TEXT, day_count INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS commerce_products (
    id INTEGER PRIMARY KEY, title TEXT NOT NULL, category TEXT NOT NULL, keyword TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'aday' CHECK (status IN ('aday','favori','reddedildi','basarili','basarisiz')),
    origin TEXT NOT NULL, score REAL, band TEXT, reliability REAL, decision TEXT, risk_level TEXT,
    margin REAL, net_profit REAL, capital REAL, analysis TEXT, analyzed_at REAL,
    created_at REAL NOT NULL, updated_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS commerce_products_score ON commerce_products(score DESC);
CREATE INDEX IF NOT EXISTS commerce_products_keyword ON commerce_products(keyword);
CREATE TABLE IF NOT EXISTS commerce_fields (
    product_id INTEGER NOT NULL REFERENCES commerce_products(id), key TEXT NOT NULL, value TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('gercek','tahmin','varsayim')), source TEXT NOT NULL, url TEXT,
    observed_at REAL NOT NULL, PRIMARY KEY (product_id, key)
);
CREATE TABLE IF NOT EXISTS commerce_suppliers (
    id INTEGER PRIMARY KEY, source TEXT NOT NULL, name TEXT NOT NULL, url TEXT, country TEXT, years REAL,
    verified INTEGER, rating REAL, response_rate REAL, trade_assurance INTEGER, transactions INTEGER,
    score REAL, first_seen REAL NOT NULL, last_seen REAL NOT NULL, UNIQUE (source, name)
);
CREATE TABLE IF NOT EXISTS commerce_supplier_history (
    id INTEGER PRIMARY KEY, supplier_id INTEGER NOT NULL REFERENCES commerce_suppliers(id),
    snapshot TEXT NOT NULL, observed_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS commerce_offers (
    id INTEGER PRIMARY KEY, product_id INTEGER REFERENCES commerce_products(id),
    side TEXT NOT NULL CHECK (side IN ('cn','tr','tr_toptan')), source TEXT NOT NULL, url TEXT NOT NULL,
    title TEXT NOT NULL, price REAL, price_max REAL, currency TEXT, moq INTEGER,
    supplier_id INTEGER REFERENCES commerce_suppliers(id), seller TEXT, seller_count INTEGER, rating REAL,
    review_count INTEGER, sold_count INTEGER, weight_g REAL, dims_cm TEXT, image_url TEXT, image_hash TEXT,
    brand TEXT, keyword TEXT NOT NULL DEFAULT '', category TEXT NOT NULL DEFAULT '', method TEXT NOT NULL,
    flags TEXT NOT NULL DEFAULT '[]', first_seen REAL NOT NULL, last_seen REAL NOT NULL, UNIQUE (source, url)
);
CREATE INDEX IF NOT EXISTS commerce_offers_keyword ON commerce_offers(keyword, side);
CREATE INDEX IF NOT EXISTS commerce_offers_product ON commerce_offers(product_id);
CREATE TABLE IF NOT EXISTS commerce_prices (
    id INTEGER PRIMARY KEY, offer_id INTEGER NOT NULL REFERENCES commerce_offers(id), price REAL NOT NULL,
    currency TEXT NOT NULL, review_count INTEGER, observed_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS commerce_prices_offer ON commerce_prices(offer_id, observed_at);
CREATE TABLE IF NOT EXISTS commerce_params (
    id INTEGER PRIMARY KEY, key TEXT NOT NULL, scope TEXT NOT NULL DEFAULT '', value REAL NOT NULL, unit TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('varsayim','kaynakli','dogrulandi')), source TEXT NOT NULL, url TEXT,
    note TEXT NOT NULL DEFAULT '', valid_from TEXT NOT NULL, valid_to TEXT, created_by TEXT NOT NULL, created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS commerce_params_key ON commerce_params(key, scope, valid_from);
CREATE TABLE IF NOT EXISTS commerce_trends (
    id INTEGER PRIMARY KEY, source TEXT NOT NULL, term TEXT NOT NULL, value REAL, unit TEXT, geo TEXT, url TEXT,
    observed_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS commerce_tasks (
    id INTEGER PRIMARY KEY, kind TEXT NOT NULL, title TEXT NOT NULL, args TEXT NOT NULL, dedup TEXT,
    status TEXT NOT NULL CHECK (status IN ('queued','running','paused','done','failed','cancelled','skipped')),
    priority INTEGER NOT NULL DEFAULT 5, attempts INTEGER NOT NULL DEFAULT 0, max_attempts INTEGER NOT NULL DEFAULT 3,
    parent_id INTEGER REFERENCES commerce_tasks(id), created_by TEXT NOT NULL, scheduled_at REAL NOT NULL DEFAULT 0,
    result TEXT, error TEXT, created_at REAL NOT NULL, started_at REAL, finished_at REAL
);
CREATE INDEX IF NOT EXISTS commerce_tasks_queue ON commerce_tasks(status, priority, scheduled_at);
CREATE TABLE IF NOT EXISTS commerce_reports (
    id INTEGER PRIMARY KEY, kind TEXT NOT NULL, day TEXT NOT NULL, title TEXT NOT NULL, content TEXT NOT NULL,
    data TEXT NOT NULL, created_at REAL NOT NULL, UNIQUE (kind, day)
);
CREATE TABLE IF NOT EXISTS commerce_feedback (
    id INTEGER PRIMARY KEY, product_id INTEGER NOT NULL REFERENCES commerce_products(id), kind TEXT NOT NULL,
    reason TEXT NOT NULL DEFAULT '', created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS commerce_predictions (
    id INTEGER PRIMARY KEY, product_id INTEGER NOT NULL REFERENCES commerce_products(id), score REAL, margin REAL,
    price REAL, monthly_units REAL, features TEXT NOT NULL, created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS commerce_sales (
    id INTEGER PRIMARY KEY, product_id INTEGER NOT NULL REFERENCES commerce_products(id),
    prediction_id INTEGER REFERENCES commerce_predictions(id), period_start TEXT NOT NULL, period_end TEXT NOT NULL,
    units INTEGER NOT NULL, returned_units INTEGER NOT NULL DEFAULT 0, net_revenue REAL NOT NULL, net_profit REAL NOT NULL,
    note TEXT NOT NULL DEFAULT '', created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS commerce_rules (
    id INTEGER PRIMARY KEY, name TEXT NOT NULL, version INTEGER NOT NULL, rule TEXT NOT NULL, lesson TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('taslak','test_gecti','test_kaldi','etkin','emekli')),
    evaluation TEXT, created_at REAL NOT NULL, updated_at REAL NOT NULL, UNIQUE (name, version)
);
CREATE TABLE IF NOT EXISTS commerce_log (
    id INTEGER PRIMARY KEY, engine TEXT NOT NULL, level TEXT NOT NULL, detail TEXT NOT NULL, created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS commerce_log_engine ON commerce_log(engine, id);

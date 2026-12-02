CREATE TABLE IF NOT EXISTS reference_sources (
    name TEXT PRIMARY KEY CHECK (name IN ('open_food_facts', 'foundation_foods', 'sr_legacy')),
    version TEXT NOT NULL,
    origin TEXT NOT NULL,
    sha256 TEXT NOT NULL CHECK (length(sha256) = 64),
    scope TEXT NOT NULL CHECK (scope IN ('production', 'fixture'))
) STRICT;

CREATE TABLE IF NOT EXISTS ingredients (
    off_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT 'open_food_facts' CHECK (source = 'open_food_facts')
        REFERENCES reference_sources(name) ON DELETE CASCADE
) STRICT;

CREATE TABLE IF NOT EXISTS ingredient_synonyms (
    off_id TEXT NOT NULL REFERENCES ingredients(off_id) ON DELETE CASCADE,
    term_key TEXT NOT NULL,
    term TEXT NOT NULL,
    is_preferred INTEGER NOT NULL CHECK (is_preferred IN (0, 1)),
    PRIMARY KEY (term_key, off_id)
) STRICT;

CREATE TABLE IF NOT EXISTS additives (
    off_id TEXT PRIMARY KEY,
    code TEXT,
    name TEXT NOT NULL,
    function TEXT,
    source TEXT NOT NULL DEFAULT 'open_food_facts' CHECK (source = 'open_food_facts')
        REFERENCES reference_sources(name) ON DELETE CASCADE
) STRICT;

CREATE INDEX IF NOT EXISTS additives_by_code ON additives(code);

CREATE TABLE IF NOT EXISTS additive_localizations (
    off_id TEXT PRIMARY KEY REFERENCES additives(off_id) ON DELETE CASCADE,
    name_ru TEXT NOT NULL
) STRICT;

CREATE TABLE IF NOT EXISTS additive_synonyms (
    off_id TEXT NOT NULL REFERENCES additives(off_id) ON DELETE CASCADE,
    term_key TEXT NOT NULL,
    term TEXT NOT NULL,
    is_preferred INTEGER NOT NULL CHECK (is_preferred IN (0, 1)),
    PRIMARY KEY (term_key, off_id)
) STRICT;

CREATE TABLE IF NOT EXISTS allergens (
    off_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT 'open_food_facts' CHECK (source = 'open_food_facts')
        REFERENCES reference_sources(name) ON DELETE CASCADE
) STRICT;

CREATE TABLE IF NOT EXISTS allergen_synonyms (
    off_id TEXT NOT NULL REFERENCES allergens(off_id) ON DELETE CASCADE,
    term_key TEXT NOT NULL,
    term TEXT NOT NULL,
    is_preferred INTEGER NOT NULL CHECK (is_preferred IN (0, 1)),
    PRIMARY KEY (term_key, off_id)
) STRICT;

CREATE INDEX IF NOT EXISTS ingredient_synonyms_by_id ON ingredient_synonyms(off_id);
CREATE INDEX IF NOT EXISTS additive_synonyms_by_id ON additive_synonyms(off_id);
CREATE INDEX IF NOT EXISTS allergen_synonyms_by_id ON allergen_synonyms(off_id);

CREATE TABLE IF NOT EXISTS usda_profiles (
    dataset TEXT NOT NULL CHECK (dataset IN ('foundation_foods', 'sr_legacy'))
        REFERENCES reference_sources(name) ON DELETE CASCADE,
    fdc_id INTEGER NOT NULL CHECK (fdc_id > 0),
    description TEXT NOT NULL,
    PRIMARY KEY (dataset, fdc_id)
) STRICT;

CREATE TABLE IF NOT EXISTS usda_nutrients (
    dataset TEXT NOT NULL REFERENCES reference_sources(name) ON DELETE CASCADE,
    nutrient_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    unit TEXT NOT NULL,
    PRIMARY KEY (dataset, nutrient_id)
) STRICT;

CREATE TABLE IF NOT EXISTS usda_nutrient_values (
    dataset TEXT NOT NULL,
    record_id INTEGER NOT NULL,
    fdc_id INTEGER NOT NULL,
    nutrient_id INTEGER NOT NULL,
    amount REAL NOT NULL,
    derivation_id INTEGER,
    PRIMARY KEY (dataset, record_id),
    FOREIGN KEY (dataset, fdc_id) REFERENCES usda_profiles(dataset, fdc_id) ON DELETE CASCADE,
    FOREIGN KEY (dataset, nutrient_id) REFERENCES usda_nutrients(dataset, nutrient_id)
) STRICT;

CREATE INDEX IF NOT EXISTS usda_values_by_profile
    ON usda_nutrient_values(dataset, fdc_id, nutrient_id, record_id);

CREATE TABLE IF NOT EXISTS ingredient_usda_links (
    ingredient_id TEXT NOT NULL REFERENCES ingredients(off_id) ON DELETE CASCADE,
    dataset TEXT NOT NULL,
    fdc_id INTEGER NOT NULL,
    priority INTEGER NOT NULL CHECK (priority >= 0),
    verified_by TEXT NOT NULL CHECK (length(trim(verified_by)) > 0),
    evidence TEXT NOT NULL CHECK (length(trim(evidence)) > 0),
    PRIMARY KEY (ingredient_id, dataset, fdc_id),
    FOREIGN KEY (dataset, fdc_id) REFERENCES usda_profiles(dataset, fdc_id) ON DELETE CASCADE
) STRICT;

CREATE INDEX IF NOT EXISTS usda_links_by_profile ON ingredient_usda_links(dataset, fdc_id);

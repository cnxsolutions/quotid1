-- Réglages d'investissement : seuil de sécurité, fourchette mensuelle, répartition PEA / CTO, objectif à long terme.
-- À exécuter dans Supabase > SQL Editor, après 2026_11_categories_types_comptes.sql.
-- Additive et idempotente : peut être rejouée sans risque. Une seule ligne (id = 1).

CREATE TABLE IF NOT EXISTS invest_settings (
    id                smallint      PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    safety_mode       text          NOT NULL DEFAULT 'months' CHECK (safety_mode IN ('months', 'fixed')),
    safety_months     numeric(5,2)  NOT NULL DEFAULT 6 CHECK (safety_months > 0),
    safety_fixed      numeric(12,2) NOT NULL DEFAULT 0 CHECK (safety_fixed >= 0),
    safety_refill_cap numeric(12,2) NOT NULL DEFAULT 150 CHECK (safety_refill_cap >= 0),
    invest_min        numeric(12,2) NOT NULL DEFAULT 400 CHECK (invest_min >= 0),
    invest_max        numeric(12,2) NOT NULL DEFAULT 500 CHECK (invest_max >= 0),
    pea_share         numeric(4,3)  NOT NULL DEFAULT 0.700 CHECK (pea_share BETWEEN 0 AND 1),
    living_estimate   numeric(12,2) CHECK (living_estimate >= 0),
    horizon_years     smallint      NOT NULL DEFAULT 20 CHECK (horizon_years BETWEEN 1 AND 60),
    target_income     numeric(12,2) CHECK (target_income >= 0),
    return_low        numeric(5,4)  NOT NULL DEFAULT 0.0300,
    return_mid        numeric(5,4)  NOT NULL DEFAULT 0.0500,
    return_high       numeric(5,4)  NOT NULL DEFAULT 0.0700,
    CHECK (invest_min <= invest_max),
    CHECK (return_low <= return_mid AND return_mid <= return_high)
);
INSERT INTO invest_settings (id) VALUES (1) ON CONFLICT (id) DO NOTHING;

-- Le bot se connecte avec la clé anon : mêmes droits que sur les tables existantes.
GRANT SELECT, INSERT, UPDATE ON invest_settings TO anon;

-- Vérification
SELECT * FROM invest_settings;

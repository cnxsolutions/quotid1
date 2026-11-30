-- Plan mensuel : investissements du point, plan proposé et virements confirmés.
-- À exécuter dans Supabase > SQL Editor, après 2026_11_reglages_investissement.sql.
-- Additive et idempotente. Remplace record_checkpoint par une version à plus de paramètres (tous facultatifs).

-- 1. Relevés : valeur des comptes d'investissement, versements confirmés et dépenses pro du mois écoulé.
ALTER TABLE checkpoints ADD COLUMN IF NOT EXISTS invest_balance numeric(12,2);
ALTER TABLE checkpoints ADD COLUMN IF NOT EXISTS invest_deposits numeric(12,2);
ALTER TABLE checkpoints ADD COLUMN IF NOT EXISTS pro_spent numeric(12,2);

-- 2. Plans : un par point (month = mois clôturé). `actual` = ce qui a vraiment été viré, confirmé au point suivant.
CREATE TABLE IF NOT EXISTS monthly_plans (
    month        date          PRIMARY KEY CHECK (extract(day FROM month) = 1),
    income       numeric(12,2) NOT NULL,
    lines        jsonb         NOT NULL,
    actual       jsonb,
    confirmed_on date,
    created_at   timestamptz   NOT NULL DEFAULT now()
);

-- 3. Nouvelle version de record_checkpoint : l'ancienne (9 paramètres) est supprimée pour ne pas laisser
--    deux fonctions homonymes que PostgREST ne saurait pas départager.
DROP FUNCTION IF EXISTS record_checkpoint(date, date, numeric, numeric, numeric, numeric, numeric, numeric, jsonb);

CREATE OR REPLACE FUNCTION record_checkpoint(
    p_month           date,
    p_taken_on        date,
    p_income          numeric,
    p_fixed_incomes   numeric,
    p_charges         numeric,
    p_charges_due     numeric,
    p_provisions      numeric,
    p_savings_target  numeric,
    p_balances        jsonb,
    p_invest_deposits numeric DEFAULT NULL,
    p_pro_spent       numeric DEFAULT NULL,
    p_plan            jsonb   DEFAULT NULL,
    p_confirmed_month date    DEFAULT NULL,
    p_confirmed       jsonb   DEFAULT NULL
) RETURNS checkpoints
LANGUAGE plpgsql
AS $$
DECLARE
    v_checkpoint checkpoints;
    v_updated    integer;
    v_pea        numeric;
BEGIN
    UPDATE accounts AS a
    SET previous_balance   = a.balance,
        balance            = (b.value ->> 'balance')::numeric,
        balance_updated_on = p_taken_on
    FROM jsonb_array_elements(p_balances) AS b(value)
    WHERE a.id = (b.value ->> 'id')::bigint;

    -- Confirmation des virements du plan précédent : une seule fois (refaire un point ne double pas les versements).
    IF p_confirmed_month IS NOT NULL AND p_confirmed IS NOT NULL THEN
        UPDATE monthly_plans
        SET actual = p_confirmed, confirmed_on = p_taken_on
        WHERE month = p_confirmed_month AND actual IS NULL;
        GET DIAGNOSTICS v_updated = ROW_COUNT;
        v_pea := COALESCE((p_confirmed ->> 'pea')::numeric, 0);
        IF v_updated > 0 AND v_pea > 0 THEN
            UPDATE accounts
            SET cumulative_deposits = COALESCE(cumulative_deposits, 0) + v_pea
            WHERE id = (SELECT min(id) FROM accounts WHERE kind = 'pea');
        END IF;
    END IF;

    INSERT INTO checkpoints (
        month, taken_on, total_balance, savings_balance, invest_balance, income, fixed_incomes,
        charges, charges_due, provisions, savings_target, invest_deposits, pro_spent
    )
    SELECT p_month, p_taken_on,
           COALESCE(sum(balance), 0),
           COALESCE(sum(balance) FILTER (WHERE kind = 'epargne'), 0),
           COALESCE(sum(balance) FILTER (WHERE kind IN ('pea', 'cto')), 0),
           p_income, p_fixed_incomes, p_charges, p_charges_due, p_provisions, p_savings_target,
           p_invest_deposits, p_pro_spent
    FROM accounts
    ON CONFLICT (month) DO UPDATE
    SET taken_on        = EXCLUDED.taken_on,
        total_balance   = EXCLUDED.total_balance,
        savings_balance = EXCLUDED.savings_balance,
        invest_balance  = EXCLUDED.invest_balance,
        income          = EXCLUDED.income,
        fixed_incomes   = EXCLUDED.fixed_incomes,
        charges         = EXCLUDED.charges,
        charges_due     = EXCLUDED.charges_due,
        provisions      = EXCLUDED.provisions,
        savings_target  = EXCLUDED.savings_target,
        invest_deposits = EXCLUDED.invest_deposits,
        pro_spent       = EXCLUDED.pro_spent
    RETURNING * INTO v_checkpoint;

    IF p_plan IS NOT NULL THEN
        INSERT INTO monthly_plans (month, income, lines)
        VALUES (p_month, p_income, p_plan)
        ON CONFLICT (month) DO UPDATE
        SET income = EXCLUDED.income, lines = EXCLUDED.lines, actual = NULL, confirmed_on = NULL;
    END IF;

    RETURN v_checkpoint;
END;
$$;

-- Le bot se connecte avec la clé anon : mêmes droits que sur les tables existantes.
GRANT SELECT, INSERT, UPDATE ON monthly_plans TO anon;
GRANT EXECUTE ON FUNCTION
    record_checkpoint(date, date, numeric, numeric, numeric, numeric, numeric, numeric, jsonb,
                      numeric, numeric, jsonb, date, jsonb) TO anon;

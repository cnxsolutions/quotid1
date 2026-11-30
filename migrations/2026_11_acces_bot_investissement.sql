-- Accès du bot aux tables créées par les migrations des lots L1 à L6.
-- Supabase active automatiquement la sécurité par ligne (RLS) sur les nouvelles tables : sans
-- politique, la clé anon du bot ne voit ni les catégories par défaut ni la ligne de réglages
-- d'investissement, et ne peut écrire ni le plan du mois ni les investissements pro (erreur 42501).
-- Les quatre tables de 2026_11_acces_bot.sql sont reprises : rejouer leur politique est sans effet.
-- À exécuter dans Supabase > SQL Editor. Idempotent : peut être rejoué sans risque.

DO $$
DECLARE
    v_table text;
BEGIN
    FOREACH v_table IN ARRAY ARRAY['categories', 'invest_settings', 'monthly_plans', 'pro_investments',
                                   'fixed_incomes', 'budget_settings', 'checkpoints', 'savings_goals'] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', v_table);
        EXECUTE format('DROP POLICY IF EXISTS bot_full_access ON %I', v_table);
        EXECUTE format(
            'CREATE POLICY bot_full_access ON %I FOR ALL TO anon USING (true) WITH CHECK (true)', v_table
        );
    END LOOP;
END;
$$;

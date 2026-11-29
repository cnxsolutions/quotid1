"""Environnement de test : des valeurs factices écrasent toujours le `.env`.

`app.core.database` crée le client Supabase dès l'import. Écraser (et non compléter) les variables garantit
qu'aucun test ne peut viser la vraie base, même si un `.env` de production est présent.
"""

import os

os.environ.update(
    {
        "SUPABASE_URL": "https://test.supabase.co",
        "SUPABASE_KEY": "fake.test.key",
        "TELEGRAM_BOT_TOKEN": "123:test",
        "TELEGRAM_ALLOWED_USER_ID": "42",
    }
)

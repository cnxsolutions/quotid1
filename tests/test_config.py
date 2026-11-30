import importlib

import app.core.config as cfg


def test_config_loads_values_from_environment():
    importlib.reload(cfg)
    assert cfg.SUPABASE_URL == "https://test.supabase.co"
    assert cfg.TELEGRAM_ALLOWED_USER_ID == 42

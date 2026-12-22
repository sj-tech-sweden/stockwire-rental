from app.config import Settings


def make_settings(**values) -> Settings:
    return Settings(_env_file=None, **{"frontend_base_url": "", "password_reset_base_url": "", **values})


def test_reset_links_follow_the_frontend_address():
    settings = make_settings(frontend_base_url="https://rental.example.com/")
    assert settings.effective_password_reset_base_url == "https://rental.example.com"
    assert settings.effective_api_base_url == "https://rental.example.com"


def test_an_own_address_for_reset_links_still_wins():
    settings = make_settings(
        frontend_base_url="https://rental.example.com", password_reset_base_url="https://reset.example.com"
    )
    assert settings.effective_password_reset_base_url == "https://reset.example.com"
    assert settings.effective_frontend_base_url == "https://rental.example.com"


def test_links_point_to_localhost_when_nothing_is_set():
    assert make_settings().effective_password_reset_base_url == "http://localhost:9000"

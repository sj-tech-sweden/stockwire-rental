"""The generated ESPHome config must match the commands the backend publishes."""

from app.domain.warehouse_leds.esp_home import generate_esphome_yaml

BINS = [(7, "A-1", 0, 9), (8, "A-2", 10, 19)]


def test_listens_on_the_command_and_bin_topics_the_backend_publishes_to():
    yaml = generate_esphome_yaml("ctrl-1", topic_suffix="shelf-a", bins=BINS)
    assert 'topic: "stockwire/shelf-a/cmd"' in yaml
    assert 'topic: "stockwire/shelf-a/bin/7"' in yaml
    assert 'topic: "stockwire/shelf-a/bin/8"' in yaml
    assert 'topic: "stockwire/shelf-a/status"' in yaml


def test_topic_suffix_defaults_to_the_controller_id():
    yaml = generate_esphome_yaml("ctrl-2", bins=BINS)
    assert 'topic: "stockwire/ctrl-2/bin/7"' in yaml


def test_has_a_state_handler_per_bin_and_state():
    yaml = generate_esphome_yaml("ctrl-1", bins=BINS)
    for state in ("next", "later", "return", "off"):
        assert f'payload: "{state}"' in yaml
    assert yaml.count('payload: "next"') == len(BINS)


def test_breathing_is_a_native_pulse_effect_and_there_are_no_lambdas():
    yaml = generate_esphome_yaml("ctrl-1", bins=BINS)
    assert "- pulse:" in yaml
    assert "name: Breathe" in yaml
    assert "effect: Breathe" in yaml
    assert "!lambda" not in yaml
    assert "lambda:" not in yaml


def test_each_bin_is_a_partition_over_its_pixel_range():
    yaml = generate_esphome_yaml("ctrl-1", led_count=120, led_pin=13, bins=BINS)
    assert "platform: esp32_rmt_led_strip" in yaml
    assert "num_leds: 120" in yaml
    assert "pin: GPIO13" in yaml
    assert yaml.count("platform: partition") == 2
    assert "from: 10" in yaml and "to: 19" in yaml


def test_without_bins_the_config_still_has_the_strip_and_command_topic():
    yaml = generate_esphome_yaml("ctrl-0")
    assert "platform: partition" not in yaml
    assert 'topic: "stockwire/ctrl-0/cmd"' in yaml


def test_credentials_with_quotes_are_escaped():
    yaml = generate_esphome_yaml("ctrl-1", mqtt_username='u"ser', mqtt_password="p\\w")
    assert 'username: "u\\"ser"' in yaml
    assert 'password: "p\\\\w"' in yaml


def test_optional_ota_password_and_api_key_only_when_given():
    plain = generate_esphome_yaml("ctrl-1")
    assert "\napi:" not in plain
    assert "password:" not in plain.split("ota:")[1].split("web_server:")[0]

    secured = generate_esphome_yaml("ctrl-1", ota_password="ota-pass", api_key="bPl+SmIBnd+z3LCSyizvQ0KzXP0R5+BS3F3xYo7+vBQ=")
    assert 'password: "ota-pass"' in secured
    assert "api:\n  encryption:" in secured

"""ESPHome YAML config generator for LED controllers.

The generated firmware is plain ESPHome configuration with no C++ lambdas.
Each bin of the controller is a partition light over its pixel range, and the
backend switches a bin by publishing a state word to ``.../bin/<mapping_id>``:

- ``next``   red, breathing (the next unit to pick)
- ``later``  orange, steady
- ``return`` green, steady
- ``off``    dark

``.../cmd`` takes ``clear`` (every bin dark) and ``identify`` (strobe every bin
for three seconds). Only the named bin changes on a state word, so other bins
lit by other users stay as they are.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from textwrap import dedent

# (mapping id, bin label, first pixel, last pixel), both pixels inclusive.
BinSpec = tuple[int, str, int, int]

# Colours a state word maps to, as ESPHome light.turn_on values (0.0 to 1.0).
STATE_COLORS = {
    "next": {"red": 1.0, "green": 0.0, "blue": 0.0, "effect": "Breathe"},
    "later": {"red": 1.0, "green": 0.4, "blue": 0.0, "effect": "None"},
    "return": {"red": 0.0, "green": 1.0, "blue": 0.0, "effect": "None"},
}

IDENTIFY_SECONDS = 3


def _quote(value: object) -> str:
    # A JSON string is also a valid YAML double-quoted scalar, so labels and
    # credentials containing quotes or backslashes cannot break the file.
    return json.dumps(str(value))


def bin_light_id(mapping_id: int) -> str:
    return f"bin_{int(mapping_id)}"


def _state_actions(mapping_id: int, state: str) -> list[str]:
    light = bin_light_id(mapping_id)
    if state == "off":
        return [f"light.turn_off: {light}"]
    spec = STATE_COLORS[state]
    return [
        "light.turn_on:",
        f"    id: {light}",
        f"    red: {spec['red']}",
        f"    green: {spec['green']}",
        f"    blue: {spec['blue']}",
        "    brightness: 1.0",
        f"    effect: {spec['effect']}",
    ]


def generate_esphome_yaml(
    controller_id: str,
    led_count: int = 300,
    led_pin: int = 5,
    mqtt_broker: str = "localhost",
    mqtt_port: int = 1883,
    mqtt_username: str = "",
    mqtt_password: str = "",
    mqtt_topic_prefix: str = "stockwire",
    topic_suffix: str | None = None,
    warehouse_id: str | None = None,
    bins: Sequence[BinSpec] = (),
    wifi_ssid: str = "YOUR_WIFI_SSID",
    wifi_password: str = "YOUR_WIFI_PASSWORD",
    ota_password: str = "",
    api_key: str = "",
) -> str:
    suffix = topic_suffix or controller_id
    # The site's warehouse id, when it has one, sits between the prefix and the controller.
    base = f"{mqtt_topic_prefix}/{warehouse_id}/{suffix}" if warehouse_id else f"{mqtt_topic_prefix}/{suffix}"
    cmd_topic = f"{base}/cmd"
    status_topic = f"{base}/status"
    light_ids = [bin_light_id(mapping_id) for mapping_id, *_ in bins]
    all_lights = [*light_ids, "bin_strip"]

    out: list[str] = [
        "esphome:",
        f"  name: {controller_id}",
        f"  friendly_name: {_quote(f'Stockwire LED {controller_id}')}",
        "",
        "esp32:",
        "  board: esp32dev",
        "  framework:",
        "    type: arduino",
        "",
        "logger:",
        "  level: INFO",
        "",
        "wifi:",
        f"  ssid: {_quote(wifi_ssid)}",
        f"  password: {_quote(wifi_password)}",
        "  fast_connect: true",
        "  ap:",
        f"    ssid: {_quote(f'{controller_id}-fallback')}",
        '    password: "stockwire123"',
        "",
        "captive_portal:",
        "",
        "mqtt:",
        f"  broker: {_quote(mqtt_broker)}",
        f"  port: {int(mqtt_port)}",
    ]
    if mqtt_username:
        out += [f"  username: {_quote(mqtt_username)}", f"  password: {_quote(mqtt_password)}"]
    out += [f"  topic_prefix: {_quote(base)}", "  on_message:"]

    out += [f"    - topic: {_quote(cmd_topic)}", '      payload: "clear"', "      then:"]
    for light in all_lights:
        out += [f"        - light.turn_off: {light}"]

    out += [f"    - topic: {_quote(cmd_topic)}", '      payload: "identify"', "      then:"]
    if light_ids:
        for light in light_ids:
            out += [f"        - light.turn_on: {{id: {light}, red: 1.0, green: 1.0, blue: 1.0, effect: Strobe}}"]
    else:
        out += ["        - light.turn_on: {id: bin_strip, red: 1.0, green: 1.0, blue: 1.0}"]
    out += [f"        - delay: {IDENTIFY_SECONDS}s"]
    for light in all_lights:
        out += [f"        - light.turn_off: {light}"]

    for mapping_id, _label, _start, _end in bins:
        topic = _quote(f"{base}/bin/{int(mapping_id)}")
        for state in ("next", "later", "return", "off"):
            out += [f"    - topic: {topic}", f'      payload: "{state}"', "      then:"]
            for action in _state_actions(mapping_id, state):
                out += [f"        {action}" if action.startswith("    ") else f"        - {action}"]

    out += [""]
    if ota_password:
        out += ["ota:", "  - platform: esphome", f"    password: {_quote(ota_password)}"]
    else:
        out += ["ota:", "  - platform: esphome"]
    out += [""]
    if api_key:
        out += ["api:", "  encryption:", f"    key: {_quote(api_key)}", ""]
    out += [
        "web_server:",
        "  port: 80",
        "",
        "status_led:",
        "  pin:",
        "    number: GPIO2",
        "    inverted: true",
        "",
        "light:",
        "  - platform: esp32_rmt_led_strip",
        "    id: bin_strip",
        '    name: "LED Strip"',
        f"    pin: GPIO{int(led_pin)}",
        f"    num_leds: {int(led_count)}",
        "    channel_colors: GRB",
        "    chipset: WS2812",
        "    default_transition_length: 0s",
        "    restore_mode: ALWAYS_OFF",
    ]
    for mapping_id, label, start, end in bins:
        out += [
            "  - platform: partition",
            f"    id: {bin_light_id(mapping_id)}",
            f"    name: {_quote(f'Bin {label}')}",
            "    segments:",
            "      - id: bin_strip",
            f"        from: {int(start)}",
            f"        to: {int(end)}",
            "    default_transition_length: 0s",
            "    restore_mode: ALWAYS_OFF",
            "    effects:",
            "      - pulse:",
            "          name: Breathe",
            "          transition_length:",
            "            on_length: 1200ms",
            "            off_length: 1200ms",
            "          update_interval: 2400ms",
            "          min_brightness: 15%",
            "          max_brightness: 100%",
            "      - strobe:",
            "          name: Strobe",
        ]

    out += [
        "",
        "sensor:",
        "  - platform: wifi_signal",
        '    name: "WiFi Signal"',
        "    update_interval: 60s",
        "  - platform: uptime",
        '    name: "Uptime"',
        "",
        "text_sensor:",
        "  - platform: wifi_info",
        "    ip_address:",
        '      name: "IP Address"',
        "    mac_address:",
        '      name: "MAC Address"',
        "",
        "interval:",
        "  - interval: 15s",
        "    then:",
        "      - mqtt.publish:",
        f"          topic: {_quote(status_topic)}",
        f"          payload: {_quote(json.dumps({'status': 'online', 'controller_id': controller_id, 'led_count': int(led_count)}))}",
    ]
    return "\n".join(out) + "\n"


def generate_secrets_template() -> str:
    return dedent("""\
        // ==========================================
        // Stockwire Rental - ESPHome LED Controller
        // ==========================================
        // Copy this file to secrets.h and fill in your values.
        // Do NOT commit secrets.h to version control.

        // WiFi
        #define WIFI_SSID "YourWiFiSSID"
        #define WIFI_PASS "YourWiFiPassword"

        // MQTT Broker
        #define MQTT_HOST "mqtt.example.com"
        #define MQTT_PORT 1883
        #define MQTT_USER "mqtt_user"
        #define MQTT_PASS "mqtt_password"

        // Stockwire Configuration
        #define TOPIC_PREFIX "stockwire"
        #define WAREHOUSE_ID "default"

        // LED Configuration
        #define LED_PIN 5
        #define LED_LENGTH 300

        // Controller (auto-generated from MAC if not set)
        // #define CONTROLLER_ID "esp-custom-id"
        // #define TOPIC_SUFFIX "custom-topic"
    """).strip()

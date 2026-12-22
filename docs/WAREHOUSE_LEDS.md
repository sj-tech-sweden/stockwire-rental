# Warehouse LEDs

> Last reviewed: 2026-08-06

## Overview

The Warehouse LEDs module provides LED controller integration for visual bin highlighting, device locating, and job-based picking guidance.

**Frontend:** WarehouseLedsSettings.vue (in Settings), WarehouseMap.vue (visualization)  
**Backend:** `/api/v1/warehouse-leds/*`  
**Protocol:** MQTT

---

## Features

- **LED Controllers** - Manage ESPHome-based LED controllers
- **Zone Mappings** - Map LEDs to warehouse zones/bins
- **Bin Highlighting** - Highlight specific bins with colors
- **Device Locating** - Flash LED at device location
- **Job Highlighting** - Highlight all bins for a job
- **ESPHome Config** - Generate ESPHome YAML for controllers

---

## Architecture

```
┌─────────────┐     ┌─────────────┐     ┌─────────────┐
│   Frontend  │────▶│   Backend   │────▶│ MQTT Broker │
│  (WebSocket)│     │   (FastAPI) │     │  (Mosquitto)│
└─────────────┘     └─────────────┘     └──────┬──────┘
                                               │
                                        ┌──────▼──────┐
                                        │   ESPHome   │
                                        │ Controllers │
                                        └──────┬──────┘
                                               │
                                        ┌──────▼──────┐
                                        │ LED Strips  │
                                        │  (WS2812B)  │
                                        └─────────────┘
```

---

## Concepts

### LED Controllers

Physical devices that control LED strips:

- ESP32/ESP8266 with ESPHome firmware
- Connected to MQTT broker
- Each controller manages multiple LED zones
- Has IP address for ESPHome API access

### LED Zones

Logical groupings of LEDs on a controller:

- Each zone maps to a warehouse area
- Contains one or more LEDs
- Can be assigned colors

### Bin Mappings

Mapping between warehouse zones and LEDs:

- Links a zone to a specific LED on a controller
- Defines default color
- Enables visual identification

---

## UI Overview

### Controller Management

1. Navigate to Settings → Warehouse LEDs
2. View list of controllers
3. Click "Add Controller" to register new
4. Enter controller details (name, IP, type)
5. Click to configure zones

### Zone Mapping

1. Open controller details
2. Click "Configure Zones"
3. Add zone mappings:
   - Select warehouse zone
   - Enter LED index on controller
   - Set default color
4. Save configuration

### LED Control (Warehouse Map)

1. Navigate to inventory page
2. Open warehouse map view
3. Click zone to highlight
4. Use controls to:
   - Highlight bins
   - Locate device
   - Clear highlights
   - Highlight job bins

### ESPHome Configuration

1. Open controller details
2. Click "Download YAML"
3. Get ESPHome configuration file
4. Flash to ESP32 device

---

## API Endpoints

### Controllers

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/warehouse-leds/controllers` | List controllers |
| `POST` | `/warehouse-leds/controllers` | Create controller |
| `GET` | `/warehouse-leds/controllers/{id}` | Get controller |
| `PATCH` | `/warehouse-leds/controllers/{id}` | Update controller |
| `DELETE` | `/warehouse-leds/controllers/{id}` | Delete controller |
| `GET` | `/warehouse-leds/controllers/{id}/zones` | Get controller zones |
| `PUT` | `/warehouse-leds/controllers/{id}/zones` | Update zones |

### Bin Mappings

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/warehouse-leds/mappings` | List mappings |
| `POST` | `/warehouse-leds/mappings` | Create mapping |
| `PUT` | `/warehouse-leds/mappings/{id}` | Update mapping |
| `DELETE` | `/warehouse-leds/mappings/{id}` | Delete mapping |
| `POST` | `/warehouse-leds/mappings/bulk` | Bulk create |

### LED Control

| Method | Endpoint | Description |
|--------|----------|-------------|
| `POST` | `/warehouse-leds/highlight` | Highlight bins |
| `POST` | `/warehouse-leds/locate/{device_id}` | Locate device |
| `POST` | `/warehouse-leds/return/{zone_id}` | Return to idle |
| `POST` | `/warehouse-leds/highlight-job/{job_id}` | Highlight job bins |
| `POST` | `/warehouse-leds/clear` | Clear all |
| `POST` | `/warehouse-leds/identify` | Identify controller |

### Status & Config

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/warehouse-leds/status` | Get system status |
| `GET` | `/warehouse-leds/esphome/{id}.yaml` | Get ESPHome YAML |
| `GET` | `/warehouse-leds/esphome/secrets-template` | Get secrets template |

---

## MQTT Topics

### Topic Structure

```
{prefix}/{controller}/bin/{mapping_id}   backend -> controller, one bin's state
{prefix}/{controller}/cmd                backend -> controller, whole-controller commands
{prefix}/{controller}/status             controller -> backend, heartbeat every 15 s
```

`{prefix}` is `MQTT_TOPIC_PREFIX` (default `stockwire`). `{controller}` is the
controller's topic suffix, which defaults to its controller ID. `{mapping_id}`
is the LED bin mapping's ID.

### Bin states

The payload is a plain word, not JSON. Publish it to `.../bin/{mapping_id}`:

| Payload | Light | Used for |
|---------|-------|----------|
| `next` | red, breathing | the next unit to pick; locate a device |
| `later` | orange, steady | units further down the walk; job highlight |
| `return` | green, steady | return location |
| `off` | dark | switching off a bin this user lit earlier |

Only the named bin changes. Colours that are not in the table are shown as
`later`. The highlight endpoints map their colour to a state with
`mqtt_client.bin_state_for`.

### Commands

Published to `.../cmd` as plain words:

| Payload | Effect |
|---------|--------|
| `clear` | every bin on the controller goes dark |
| `identify` | every bin strobes white for three seconds |

---

## ESPHome Configuration

### Generated YAML

`GET /api/v1/warehouse-leds/esphome/{controller_id}.yaml` returns the config
generated by `backend/app/domain/warehouse_leds/esp_home.py` from the
controller's bin mappings. It is plain ESPHome configuration with **no C++
lambdas**:

- an ESP32 with WiFi, MQTT (credentials from the app's MQTT settings), and an
  optional OTA password and API key;
- one addressable strip (`esp32_rmt_led_strip`, WS2812, GRB) with the
  controller's LED count, on GPIO 5 by default;
- one `partition` light per bin, over that bin's pixel range. Each bin has a
  `Breathe` effect, a `pulse` that fades between 15 % and 100 % over about 2.4 s,
  and a `Strobe` effect;
- `mqtt.on_message` handlers for each bin's four state words and for `clear`
  and `identify`;
- a 15 s status heartbeat on `.../status`.

**Regenerate and reflash a controller after its bin mappings change.** The
bins are compiled into the firmware, so a new bin has no topic and no light
until the controller is reflashed.

The config is checked with `esphome config` (ESPHome 2026.12.1), which validates
the YAML and the component settings. It has not been run on a controller in
this repository. Test a new controller on the bench before relying on it for
picking, in particular the breathing speed and the colour of each state.

### Secrets

The generator writes the MQTT and WiFi values directly into the YAML, so treat
the downloaded file as a secret. `GET /api/v1/warehouse-leds/esphome/secrets-template`
returns a `secrets.h` template. The generated ESPHome config does not read it.

---

## Data Model

### LED Controller

```json
{
  "id": "uuid",
  "name": "Main Warehouse Controller",
  "ip_address": "192.168.1.100",
  "type": "esp32",
  "status": "online",
  "zones": [...],
  "created_at": "2026-08-06T10:00:00Z"
}
```

### LED Bin Mapping

```json
{
  "id": "uuid",
  "controller_id": "uuid",
  "zone_id": "uuid",
  "led_index": 5,
  "color": "#00FF00",
  "created_at": "2026-08-06T10:00:00Z"
}
```

---

## Workflow Examples

### Highlighting Bins for a Job

1. Operator selects job in UI
2. Clicks "Highlight Bins"
3. Backend:
   - Queries job requirements
   - Finds linked devices
   - Looks up device locations
   - Gets LED mappings for locations
4. Sends MQTT messages to controllers
5. LEDs light up at bin locations

### Locating a Device

1. Operator searches for device
2. Clicks "Locate" button
3. Backend:
   - Gets device location
   - Finds LED mapping
   - Sends locate command
4. LED flashes at device location
5. Operator clicks "Return" to stop

---

## Hardware Requirements

### Supported Controllers

- ESP32 dev board
- ESP8266 dev board (limited)

### LED Types

- WS2812B (NeoPixel) - Recommended
- SK6812 (RGBW)
- APA102 (SPI)

### Wiring

- LED strip power: 5V or 12V
- Data pin: GPIO5 (configurable)
- Power supply: 5A per 50 LEDs (WS2812B)

---

## Limitations

- No real-time feedback from LEDs
- No brightness control per LED (global only)
- No LED animation effects
- No multi-controller synchronization
- No LED health monitoring

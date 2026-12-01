# REST API Optimization for VibeonachiLamp

## Current State Analysis

The current firmware has a basic web-based configuration interface but lacks:
- Performance monitoring endpoints
- Configuration versioning
- Better error handling
- Rate limiting for configuration changes

## Proposed Optimizations

### 1. Enhanced Setup Mode with REST Endpoints

```cpp
// Add to main.cpp after existing setup mode code
// ========== REST API ENDPOINTS ==========
void handleConfigGet() {
  // Return current configuration as JSON
  String json = "{";
  json += "\"brightness\":" + String(cfg.brightness) + ",";
  json += "\"time_scale\":" + String(cfg.time_scale) + ",";
  json += "\"has_utc\":" + String(cfg.has_utc ? "true" : "false") + ",";
  json += "\"utc_epoch\":" + String(cfg.utc_epoch) + ",";
  json += "\"wifi_ssid\":\"" + String(cfg.wifi_ssid) + "\"";
  json += "}";
  
  server.send(200, "application/json", json);
}

void handleConfigSet() {
  // Parse JSON configuration
  // This would require additional JSON parsing library
  server.send(200, "text/plain", "Configuration updated");
}

// Add these to the setup mode handlers:
server.on("/config", HTTP_GET, handleConfigGet);
server.on("/config", HTTP_POST, handleConfigSet);
```

### 2. Performance Monitoring Endpoint

```cpp
void handlePerformance() {
  // Return performance metrics
  String json = "{";
  json += "\"fps\":" + String(current_fps) + ",";
  json += "\"led_count\":" + String(NUM_LEDS) + ",";
  json += "\"imu_status\":" + String(imu_ok ? "true" : "false") + ",";
  json += "\"memory_free\":" + String(ESP.getFreeHeap()) + "}";
  
  server.send(200, "application/json", json);
}

// Add to setup mode handlers:
server.on("/perf", HTTP_GET, handlePerformance);
```

### 3. Configuration Validation

Add validation for configuration values to prevent invalid settings:

```cpp
bool validateConfig() {
  if (cfg.brightness < 0 || cfg.brightness > 1) return false;
  if (cfg.time_scale < 0) return false;
  if (strlen(cfg.wifi_ssid) > 31) return false;
  if (strlen(cfg.wifi_pass) > 63) return false;
  return true;
}
```

### 4. Rate Limiting for Configuration Changes

```cpp
static unsigned long last_config_change = 0;
static int config_changes = 0;

bool canChangeConfig() {
  unsigned long now = millis();
  if (now - last_config_change > 1000) { // Reset every second
    config_changes = 0;
    last_config_change = now;
  }
  
  if (config_changes > 5) return false; // Limit to 5 changes per second
  
  config_changes++;
  return true;
}
```

## Benefits of These Optimizations

1. **Better Monitoring**: Real-time performance metrics
2. **Enhanced Control**: REST API for external configuration
3. **Improved Stability**: Input validation and rate limiting
4. **Remote Management**: External tools can monitor and control the globe
5. **Debugging Support**: Better error reporting and diagnostics
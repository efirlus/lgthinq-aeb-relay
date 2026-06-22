# LG ThinQ AEB Relay

[한국어](README.ko.md)

Server-side AndroidEdgeBridge-compatible relay for SmartThings Edge drivers.

This is intended for users who already install the existing **LG ThinQ Bridge**
SmartThings Edge driver, but do not want to keep an Android phone, tablet, or
emulator running just to provide Android EdgeBridge.

The relay provides only the small AEB surface observed from LG ThinQ Bridge:

- mDNS advertisement: `_edgebridge._tcp.local` as `AndroidEdgeBridge`
- `GET|POST /api/ping`
- `GET|POST|PUT|DELETE /api/forward?url=<https target>`

By default, `/api/forward` allows only LG ThinQ API hosts:

```text
*.lgthinq.com,lgthinq.com
```

## Docker Compose

Linux host networking is recommended because SmartThings Hub/Station discovers
the relay through mDNS multicast.

Save this `docker-compose.yml` on your NAS/Linux host:

```yaml
services:
  lgthinq-aeb-relay:
    build:
      context: https://github.com/efirlus/lgthinq-aeb-relay.git#main
      dockerfile: Dockerfile
    image: lgthinq-aeb-relay:latest
    container_name: lgthinq-aeb-relay
    restart: unless-stopped
    network_mode: host
    environment:
      AEB_PORT: "8080"
      AEB_LOG_LEVEL: "WARNING"
      # AEB_ADVERTISE_IP: "192.168.1.10"
```

Then run:

```bash
docker compose up -d --build
```

Alternatively, clone the repository:

```bash
git clone https://github.com/efirlus/lgthinq-aeb-relay.git
cd lgthinq-aeb-relay
docker compose up -d --build
```

The default port is `8080`.

If you use UFW, allow your SmartThings Hub/Station subnet to reach the relay:

```bash
sudo ufw allow from 192.168.1.0/24 to any port 8080 proto tcp
```

Use your own LAN subnet in that command.

## Configuration

Set options in `docker-compose.yml` environment variables.

| Variable | Default | Purpose |
| --- | --- | --- |
| `AEB_PORT` | `8080` | HTTP listen port and advertised mDNS port |
| `AEB_BIND` | `0.0.0.0` | HTTP bind address |
| `AEB_ADVERTISE_IP` | auto | IP advertised through mDNS |
| `AEB_ADVERTISE_PORT` | `AEB_PORT` | Port advertised through mDNS |
| `AEB_INSTANCE` | `AndroidEdgeBridge` | mDNS instance name |
| `AEB_ALLOWED_HOSTS` | `*.lgthinq.com,lgthinq.com` | Comma-separated forward allowlist |
| `AEB_FORWARD_TIMEOUT` | `20` | Upstream HTTP timeout in seconds |
| `AEB_LOG_LEVEL` | `WARNING` | Python log level |
| `AEB_NO_MDNS` | unset | Set to `true` to disable mDNS |

For unusual multi-interface systems, set `AEB_ADVERTISE_IP` explicitly:

```yaml
environment:
  AEB_PORT: "8080"
  AEB_ADVERTISE_IP: "192.168.1.10"
```

## SmartThings Setup

1. Install the existing LG ThinQ Bridge Edge driver through its SmartThings
   channel.
2. Start this relay on the same LAN as the SmartThings Hub/Station.
3. In the SmartThings app, let the driver auto-discover `AndroidEdgeBridge`.
4. Enter your LG ThinQ PAT and region in the driver settings.

Observed working flow:

- `GET https://api-kic.lgthinq.com/devices`
- `GET https://api-kic.lgthinq.com/devices/{id}/state`
- `POST https://api-kic.lgthinq.com/devices/{id}/control`

Observed air conditioner control payloads:

```json
{"operation":{"airConOperationMode":"POWER_ON"}}
{"operation":{"airConOperationMode":"POWER_OFF"}}
```

After those control calls, the existing driver continued polling
`/devices/{id}/state` successfully. The original capture did not store upstream
response bodies, so this relay intentionally does not inspect or depend on the
LG state schema.

The relay does not store request logs by default and logs only warnings/errors
unless `AEB_LOG_LEVEL` is changed.

## MQTT Realtime Push

LG ThinQ Bridge has a beta "Realtime Push" option that requires MQTT support in
AndroidEdgeBridge. This relay does **not** implement that MQTT bridge yet.

Keep that beta option disabled when using this relay. Polling and control still
work normally. If the option is enabled, the driver should fall back to polling,
but realtime push will not connect through this relay.

## Security Notes

This program is a LAN HTTP relay. Keep it reachable only from your trusted home
network or the SmartThings Hub/Station subnet.

The default forward allowlist blocks non-LG hosts. Do not broaden it unless you
understand the risk.

## Local Run

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
python aeb_relay.py
```

Run tests:

```bash
python -m unittest
```

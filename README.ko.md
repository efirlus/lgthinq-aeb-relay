# LG ThinQ AEB Relay

[English](README.md)

SmartThings Edge 드라이버용 서버형 AndroidEdgeBridge 호환 릴레이입니다.

이 프로젝트는 기존 **[LG ThinQ Bridge](https://cafe.naver.com/dothesmartthings)** SmartThings Edge 드라이버를 그대로
사용하되, Android EdgeBridge를 제공하기 위해 안드로이드 폰, 태블릿, 에뮬레이터를
계속 켜두고 싶지 않은 사용자를 위한 것입니다.

LG ThinQ Bridge에서 실제 관찰한 최소 AEB 기능만 제공합니다.

- mDNS 광고: `_edgebridge._tcp.local` / `AndroidEdgeBridge`
- `GET|POST /api/ping`
- `GET|POST|PUT|DELETE /api/forward?url=<https target>`

기본적으로 `/api/forward`는 LG ThinQ API 호스트만 허용합니다.

```text
*.lgthinq.com,lgthinq.com
```

## Docker Compose

SmartThings Hub/Station은 mDNS multicast로 릴레이를 찾기 때문에 Linux host
networking을 권장합니다.

NAS 또는 Linux 호스트에 아래 `docker-compose.yml`을 저장하세요.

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

실행:

```bash
docker compose up -d --build
```

또는 저장소를 clone해서 실행할 수도 있습니다.

```bash
git clone https://github.com/efirlus/lgthinq-aeb-relay.git
cd lgthinq-aeb-relay
docker compose up -d --build
```

기본 포트는 `8080`입니다.

UFW를 사용한다면 SmartThings Hub/Station이 있는 LAN 대역에서 릴레이 포트에
접근할 수 있게 열어야 합니다.

```bash
sudo ufw allow from 192.168.1.0/24 to any port 8080 proto tcp
```

위 명령의 대역은 본인 LAN 환경에 맞게 바꾸세요.

## 설정

옵션은 `docker-compose.yml`의 environment 값으로 설정합니다.

| 변수 | 기본값 | 설명 |
| --- | --- | --- |
| `AEB_PORT` | `8080` | HTTP listen 포트 및 mDNS 광고 포트 |
| `AEB_BIND` | `0.0.0.0` | HTTP bind 주소 |
| `AEB_ADVERTISE_IP` | 자동 감지 | mDNS에 광고할 IP |
| `AEB_ADVERTISE_PORT` | `AEB_PORT` | mDNS에 광고할 포트 |
| `AEB_INSTANCE` | `AndroidEdgeBridge` | mDNS instance 이름 |
| `AEB_ALLOWED_HOSTS` | `*.lgthinq.com,lgthinq.com` | forward 허용 호스트 목록 |
| `AEB_FORWARD_TIMEOUT` | `20` | upstream HTTP timeout, 초 단위 |
| `AEB_LOG_LEVEL` | `WARNING` | Python 로그 레벨 |
| `AEB_NO_MDNS` | 미설정 | `true`로 설정하면 mDNS 비활성화 |

여러 네트워크 인터페이스가 있는 시스템에서 자동 감지가 틀리면
`AEB_ADVERTISE_IP`를 직접 지정하세요.

```yaml
environment:
  AEB_PORT: "8080"
  AEB_ADVERTISE_IP: "192.168.1.10"
```

## SmartThings 설정

1. 기존 LG ThinQ Bridge Edge 드라이버를 SmartThings 채널에서 설치합니다.
2. 이 릴레이를 SmartThings Hub/Station과 같은 LAN에서 실행합니다.
3. SmartThings 앱에서 드라이버가 `AndroidEdgeBridge`를 자동검색하게 둡니다.
4. 드라이버 설정에 LG ThinQ PAT와 region을 입력합니다.

실제로 동작 확인한 흐름:

- `GET https://api-kic.lgthinq.com/devices`
- `GET https://api-kic.lgthinq.com/devices/{id}/state`
- `POST https://api-kic.lgthinq.com/devices/{id}/control`

관찰된 에어컨 제어 payload:

```json
{"operation":{"airConOperationMode":"POWER_ON"}}
{"operation":{"airConOperationMode":"POWER_OFF"}}
```

위 제어 호출 이후에도 기존 드라이버는 `/devices/{id}/state` polling을 정상적으로
계속 수행했습니다. 원본 캡처는 upstream 응답 body를 저장하지 않았으므로, 이
릴레이도 LG state schema를 해석하거나 의존하지 않습니다.

릴레이는 기본적으로 request log를 저장하지 않고, `AEB_LOG_LEVEL`을 바꾸지 않는 한
warning/error만 출력합니다.

## MQTT 실시간 푸시

LG ThinQ Bridge에는 AndroidEdgeBridge의 MQTT 기능을 요구하는 beta
"Realtime Push" 옵션이 있습니다. 이 릴레이는 아직 MQTT bridge 기능을 구현하지
않았습니다.

이 릴레이를 사용할 때는 해당 beta 옵션을 꺼두세요. polling과 제어는 정상 동작합니다.
옵션을 켜도 드라이버는 polling으로 fallback해야 하지만, 이 릴레이를 통해 실시간
push가 연결되지는 않습니다.

## 보안 메모

이 프로그램은 LAN HTTP 릴레이입니다. 신뢰할 수 있는 홈 네트워크 또는
SmartThings Hub/Station이 있는 subnet에서만 접근 가능하게 두세요.

기본 forward allowlist는 LG가 아닌 호스트를 차단합니다. 위험을 이해하지 못했다면
허용 범위를 넓히지 마세요.

## 로컬 실행

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
python aeb_relay.py
```

테스트:

```bash
python -m unittest
```

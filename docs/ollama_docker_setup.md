# Ollama Docker 접근 설정 가이드

## 문제 상황
Ollama가 `127.0.0.1:11434`에서만 리스닝하고 있어서 Docker 컨테이너에서 접근할 수 없습니다.

```bash
$ ss -tlnp | grep 11434
LISTEN 0  4096  127.0.0.1:11434  0.0.0.0:*
```

## 해결 방법

### 방법 1: Systemd 서비스 설정 (추천)

1. **Systemd 서비스 파일 편집**
```bash
sudo systemctl edit ollama
```

2. **환경 변수 추가**
```ini
[Service]
Environment="OLLAMA_HOST=0.0.0.0:11434"
```

3. **서비스 재시작**
```bash
sudo systemctl daemon-reload
sudo systemctl restart ollama
```

4. **확인**
```bash
ss -tlnp | grep 11434
# 출력: LISTEN 0  4096  0.0.0.0:11434  0.0.0.0:*
```

---

### 방법 2: 환경 변수로 수동 실행

1. **기존 Ollama 프로세스 종료**
```bash
sudo pkill ollama
```

2. **환경 변수 설정 후 실행**
```bash
OLLAMA_HOST=0.0.0.0:11434 ollama serve
```

---

### 방법 3: Docker 네트워크 모드 변경 (대안)

`docker-compose.yaml`에서 backend 서비스를 host 네트워크 모드로 변경:

```yaml
services:
  backend:
    network_mode: "host"
    # ports 섹션 제거 (host 모드에서는 불필요)
```

**주의**: 이 방법은 다른 네트워크 설정에 영향을 줄 수 있습니다.

---

## 테스트

설정 후 Docker 컨테이너에서 접근 테스트:

```bash
# 호스트에서
curl http://172.17.0.1:11434/api/tags

# Docker 컨테이너에서
docker-compose exec backend python -c "
import httpx
import asyncio

async def test():
    async with httpx.AsyncClient() as client:
        r = await client.get('http://172.17.0.1:11434/api/tags')
        print(r.json())

asyncio.run(test())
"
```

성공하면 모델 리스트가 출력됩니다.

---

## Wikipedia RAG 시딩 재실행

Ollama 설정 완료 후:

```bash
docker-compose exec backend python scripts/seed_wiki.py
```

예상 출력:
```
🚀 Starting Wiki Seeding for 13 keywords...
 -> Searching: 비트코인
    [EMBED] Generating embedding for: 비트코인
✓ Generated 768-dim embedding for: 비트코인은...
    [OK] Saved: 비트코인 (15234 chars, 768-dim embedding)
```

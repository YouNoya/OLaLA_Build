FROM python:3.10-slim

ENV PYTHONUNBUFFERED=1

WORKDIR /app

# 필수 라이브러리 설치
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 소스 코드 복사
COPY ./app ./app

# FastAPI 실행 (비동기 워커 활용)
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
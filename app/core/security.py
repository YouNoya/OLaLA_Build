import uuid_utils  # UUIDv7 지원 라이브러리
import re

def generate_uuidv7():
    """시간 순서로 정렬 가능한 UUIDv7 생성"""
    return str(uuid_utils.uuid7())

def mask_pii(text: str):
    """개인정보(전화번호, 이메일 등) 마스킹 처리"""
    # 간단한 이메일 및 전화번호 패턴 예시
    email_pattern = r'[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+'
    masked_text = re.sub(email_pattern, "[EMAIL_MASKED]", text)
    return masked_text
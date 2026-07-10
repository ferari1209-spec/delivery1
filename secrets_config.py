"""API 키 등 비밀 설정 로드 (st.secrets / .streamlit/secrets.toml)."""

from __future__ import annotations

GEMINI_API_KEY_NAME = "GEMINI_API_KEY"
GEMINI_MODEL_NAME = "GEMINI_MODEL"

# 무료 한도가 남아 있는 모델을 우선 시도 (앞에서부터)
DEFAULT_GEMINI_MODELS = (
    "gemini-2.0-flash-lite",
    "gemini-1.5-flash",
    "gemini-2.0-flash",
)

SECRETS_SETUP_HINT = (
    "Streamlit Cloud: 앱 Settings → Secrets / "
    "로컬: `.streamlit/secrets.toml.example`을 복사해 `.streamlit/secrets.toml` 생성 후 "
    f"`{GEMINI_API_KEY_NAME}`를 설정해 주세요."
)


def _get_streamlit_secret(key: str) -> str | None:
    """Streamlit secrets.toml 또는 Streamlit Cloud Secrets 값을 읽는다."""
    try:
        import streamlit as st

        if key not in st.secrets:
            return None

        value = st.secrets[key]
        if value is None:
            return None

        text = str(value).strip()
        return text or None
    except Exception:
        return None


def get_gemini_api_key() -> str | None:
    """Gemini API 키를 st.secrets에서 반환한다."""
    return _get_streamlit_secret(GEMINI_API_KEY_NAME)


def get_gemini_api_key_or_raise() -> str:
    """Gemini API 키를 st.secrets에서 반환한다. 없으면 설정 안내 예외를 발생시킨다."""
    api_key = get_gemini_api_key()
    if api_key:
        return api_key

    raise ValueError(
        f"{GEMINI_API_KEY_NAME}가 설정되지 않았습니다. {SECRETS_SETUP_HINT}"
    )


def get_gemini_model_candidates() -> list[str]:
    """사용할 Gemini 모델 후보 목록을 st.secrets에서 반환한다."""
    configured = _get_streamlit_secret(GEMINI_MODEL_NAME)
    if configured:
        return [configured, *[model for model in DEFAULT_GEMINI_MODELS if model != configured]]
    return list(DEFAULT_GEMINI_MODELS)

import os
from typing import Optional
from dotenv import load_dotenv

# Automatically load environment variables from .env
load_dotenv()

def get_llm(model_name: Optional[str] = None, temperature: float = 0.0, max_tokens: Optional[int] = None, is_vision: bool = False):
    """
    LLM Factory driven 100% by .env variables.
    Reads LLM_PROVIDER, LLM_MODEL, and LLM_API_KEY directly from .env without hardcoded model defaults.
    """
    provider = os.getenv("LLM_PROVIDER", "").lower().strip()
    api_key = os.getenv("LLM_API_KEY") or os.getenv("EMAIL_API_KEY")

    if not model_name:
        if is_vision:
            model_name = os.getenv("VISION_MODEL") or os.getenv("LLM_MODEL")
        else:
            model_name = os.getenv("LLM_MODEL")

    if not model_name:
        raise RuntimeError("LLM_MODEL is missing from .env")

    timeout = float(os.getenv("LLM_TIMEOUT", "120.0"))
    kwargs = {"temperature": temperature, "timeout": timeout}
    if max_tokens is not None:
        kwargs["max_tokens"] = max_tokens

    print(f"[DEBUG LLM_FACTORY] Provider: '{provider}' | Model: '{model_name}' | Timeout: {timeout}s")

    if provider == "openai":
        from langchain_openai import ChatOpenAI
        if not api_key:
            raise RuntimeError("LLM_API_KEY is missing from .env")
        return ChatOpenAI(model=model_name, api_key=api_key, **kwargs)

    elif provider == "gemini":
        try:
            from langchain_google_genai import ChatGoogleGenerativeAI  # type: ignore
        except ImportError:
            raise RuntimeError(
                "langchain-google-genai package is not installed. "
                "Install it using: pip install langchain-google-genai"
            )
        if not api_key:
            raise RuntimeError("LLM_API_KEY is missing from .env")
        # Google GenAI uses request_timeout
        kwargs.pop("timeout", None)
        return ChatGoogleGenerativeAI(model=model_name, google_api_key=api_key, request_timeout=timeout, **kwargs)

    else:
        # Default: Groq
        from langchain_groq import ChatGroq
        if not api_key:
            raise RuntimeError("LLM_API_KEY is missing from .env")
        return ChatGroq(model_name=model_name, groq_api_key=api_key, **kwargs)







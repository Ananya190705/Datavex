
import json
from abc import ABC, abstractmethod

from google import genai
from groq import Groq
from sentence_transformers import SentenceTransformer

from ..config import settings


# ---------------- LLM INTERFACE ----------------

class LLMProvider(ABC):

    @abstractmethod
    def generate_text(self, system_prompt: str, user_prompt: str) -> str:
        raise NotImplementedError

    @abstractmethod
    def generate_json(self, system_prompt: str, user_prompt: str) -> dict:
        raise NotImplementedError


# ---------------- EMBEDDING INTERFACE ----------------

class EmbeddingProvider(ABC):

    @abstractmethod
    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        raise NotImplementedError

    @abstractmethod
    def embed_query(self, text: str) -> list[float]:
        raise NotImplementedError


# ---------------- JSON PARSER ----------------

def _parse_json_object(raw: str, provider_name: str) -> dict:

    if not raw or not raw.strip():
        raise ValueError(f"{provider_name} returned an empty response")

    raw = raw.strip()

    if raw.startswith("```"):
        lines = [
            line for line in raw.splitlines()
            if not line.strip().startswith("```")
        ]
        raw = "\n".join(lines).strip()

    try:
        parsed = json.loads(raw)

    except json.JSONDecodeError as exc:
        raise ValueError(
            f"{provider_name} returned invalid JSON: {exc}"
        ) from exc

    if not isinstance(parsed, dict):
        raise ValueError(
            f"{provider_name} returned JSON, but it was not an object"
        )

    return parsed


# ---------------- GROQ LLM PROVIDER ----------------

class GroqLLMProvider(LLMProvider):

    def __init__(self):

        if not settings.GROQ_API_KEY:
            raise RuntimeError("GROQ_API_KEY is not set")

        self.client = Groq(api_key=settings.GROQ_API_KEY)
        self.model = settings.GROQ_MODEL

    def generate_text(self, system_prompt: str, user_prompt: str) -> str:

        response = self.client.chat.completions.create(
            model=self.model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.2,
            max_completion_tokens=4096,
        )

        return (response.choices[0].message.content or "").strip()

    def generate_json(self, system_prompt: str, user_prompt: str) -> dict:

        json_instruction = (
            system_prompt
            + "\n\nReturn ONLY one valid JSON object. "
            "Do not include Markdown fences or commentary. "
            "Keep descriptions concise. "
            "Avoid repeating information. "
            "Use empty arrays when information is unavailable. "
            "Do not invent missing information."
        )

        response = self.client.chat.completions.create(
            model=self.model,
            messages=[
                {"role": "system", "content": json_instruction},
                {"role": "user", "content": user_prompt},
            ],
            response_format={"type": "json_object"},
            max_completion_tokens=8192,
            temperature=0.1,
        )

        choice = response.choices[0]
        raw = (choice.message.content or "").strip()

        if not raw:
            raise ValueError("Groq returned an empty JSON response")

        if choice.finish_reason == "length":
            raise ValueError("Groq reached its completion-token limit")

        parsed = _parse_json_object(raw, "Groq")

        print("[LLM] Groq JSON generated successfully.")

        return parsed


# ---------------- GEMINI LLM PROVIDER ----------------

class GeminiLLMProvider(LLMProvider):

    def __init__(self):

        if not settings.GEMINI_API_KEY:
            raise RuntimeError("GEMINI_API_KEY is not set")

        self.client = genai.Client(api_key=settings.GEMINI_API_KEY)
        self.model = settings.LLM_MODEL

    def generate_text(self, system_prompt: str, user_prompt: str) -> str:

        response = self.client.models.generate_content(
            model=self.model,
            contents=f"{system_prompt}\n\n{user_prompt}",
        )

        return (response.text or "").strip()

    def generate_json(self, system_prompt: str, user_prompt: str) -> dict:

        instruction = (
            f"{system_prompt}\n\n"
            "Return ONLY a valid JSON object. "
            "Do not include Markdown fences or commentary. "
            "Keep descriptions concise. "
            "Do not invent missing information."
        )

        response = self.client.models.generate_content(
            model=self.model,
            contents=f"{instruction}\n\n{user_prompt}",
            config={
                "temperature": 0.1,
                "response_mime_type": "application/json",
            },
        )

        raw = (response.text or "").strip()
        parsed = _parse_json_object(raw, "Gemini")

        print("[LLM] Gemini JSON generated successfully.")

        return parsed


# ---------------- FALLBACK LLM PROVIDER ----------------

class FallbackLLMProvider(LLMProvider):

    def __init__(self, primary: LLMProvider, backup: LLMProvider):

        self.primary = primary
        self.backup = backup

    def generate_text(self, system_prompt: str, user_prompt: str) -> str:

        try:
            print("[LLM] Using Groq...")
            return self.primary.generate_text(system_prompt, user_prompt)

        except Exception as exc:
            print(f"[LLM] Groq failed: {exc}")
            print("[LLM] Switching to Gemini...")

            return self.backup.generate_text(system_prompt, user_prompt)

    def generate_json(self, system_prompt: str, user_prompt: str) -> dict:

        try:
            print("[LLM] Using Groq for JSON...")
            return self.primary.generate_json(system_prompt, user_prompt)

        except Exception as exc:
            print(f"[LLM] Groq failed: {exc}")
            print("[LLM] Switching to Gemini...")

            return self.backup.generate_json(system_prompt, user_prompt)


# ---------------- LOCAL EMBEDDING PROVIDER ----------------

class LocalEmbeddingProvider(EmbeddingProvider):

    _model = None

    MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"

    def __init__(self):

        # Load the model only once and reuse it.
        if LocalEmbeddingProvider._model is None:

            print("[EMBEDDING] Loading local MiniLM model...")

            LocalEmbeddingProvider._model = SentenceTransformer(
                self.MODEL_NAME
            )

            print("[EMBEDDING] Local MiniLM model loaded successfully.")

        self.model = LocalEmbeddingProvider._model

        self.batch_size = 32

    def embed_documents(self, texts: list[str]) -> list[list[float]]:

        if not texts:
            return []

        vectors = []

        for i in range(0, len(texts), self.batch_size):

            batch = texts[i:i + self.batch_size]

            embeddings = self.model.encode(
                batch,
                convert_to_numpy=True,
                normalize_embeddings=True,
                show_progress_bar=False,
            )

            batch_vectors = embeddings.tolist()

            if len(batch_vectors) != len(batch):
                raise RuntimeError(
                    "Embedding count does not match input count"
                )

            vectors.extend(batch_vectors)

            print(
                f"[EMBEDDING] Processed "
                f"{min(i + len(batch), len(texts))}/{len(texts)} chunks"
            )

        return vectors

    def embed_query(self, text: str) -> list[float]:

        if not text or not text.strip():
            raise ValueError("Query text cannot be empty")

        embedding = self.model.encode(
            text,
            convert_to_numpy=True,
            normalize_embeddings=True,
            show_progress_bar=False,
        )

        return embedding.tolist()


# ---------------- PROVIDER FACTORIES ----------------

def get_llm_provider() -> LLMProvider:

    groq_provider = GroqLLMProvider()
    gemini_provider = GeminiLLMProvider()

    return FallbackLLMProvider(
        primary=groq_provider,
        backup=gemini_provider,
    )


def get_embedding_provider() -> EmbeddingProvider:

    return LocalEmbeddingProvider()

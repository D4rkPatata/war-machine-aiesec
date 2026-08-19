"""Configuración central. Todo lo ajustable vive acá o en el .env."""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

RAIZ = Path(__file__).resolve().parent.parent
DIR_DATA = RAIZ / "data"
# Vercel sirve `public/` como asset estático desde la CDN, sin pasar por la
# función. El frontend vive ahí por eso: es lo que ya funcionaba en `main`.
DIR_PUBLIC = RAIZ / "public"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=RAIZ / ".env", env_file_encoding="utf-8", extra="ignore"
    )

    gemini_api_key: str = ""

    # Un único modelo para TODAS las llamadas de generación, para no repartir
    # el consumo entre cuotas distintas. Los embeddings tienen cuota aparte.
    gemini_model: str = "gemini-3.1-flash-lite"
    gemini_embed_model: str = "gemini-embedding-001"

    # 768 dimensiones alcanzan de sobra para similitud de requisitos y hacen
    # el coseno ~4x más barato que las 3072 por defecto.
    embed_dim: int = 768
    embed_batch: int = 100

    # Umbrales de la Fase 3. Deciden por COBERTURA LÉXICA (proporción de las
    # raíces del requisito presentes en el CV), no por coseno: se midió que
    # los embeddings no separan matches de gaps en este dominio. Ver el
    # docstring de services/matching.py.
    umbral_lexico_directo: float = 0.55
    umbral_lexico_parcial: float = 0.25
    # Rescate semántico: cuántos "anchos de distribución" por encima de la
    # mediana tiene que estar el coseno para promover un gap a parcial.
    # Nunca promueve a directo.
    umbral_rescate_z: float = 1.8

    max_reintentos_generacion: int = 1

    # Guardas de tamaño: un CV de 30K chars son ~40 páginas. Más que eso es
    # un archivo raro y conviene cortar antes de gastar tokens.
    max_chars_cv: int = 30_000
    max_chars_oportunidad: int = 15_000
    # Por debajo de esto asumimos PDF escaneado y mandamos el binario a Gemini.
    min_chars_texto_pdf: int = 200
    max_bytes_archivo: int = 8 * 1024 * 1024

    # 60s por llamada. Con reintentos de red (3) y del validador (2), un
    # timeout más alto acumula muy por encima del límite de la función.
    timeout_gemini: float = 60.0
    reintentos_red: int = 3

    log_level: str = "INFO"

    @property
    def configurado(self) -> bool:
        return bool(self.gemini_api_key)


@lru_cache
def get_settings() -> Settings:
    return Settings()

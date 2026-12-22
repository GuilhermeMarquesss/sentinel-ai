import json
import os
from threading import Lock

MODEL = "sentence-transformers/all-MiniLM-L6-v2"
REVISION = "c9745ed1d9f207416be6d2e6f8de32d1f16199bf"
ENCODER = f"{MODEL}@{REVISION}"
_lock = Lock()
_model = None


class EncoderUnavailable(Exception):
    pass


def embed(texts: list[str]) -> list[str]:
    global _model
    with _lock:
        try:
            if _model is None:
                from sentence_transformers import SentenceTransformer

                _model = SentenceTransformer(
                    MODEL,
                    revision=REVISION,
                    device="cpu",
                    local_files_only=True,
                    cache_folder=os.getenv("EMBEDDING_CACHE"),
                    trust_remote_code=False,
                )
            vectors = _model.encode(
                texts, normalize_embeddings=True, show_progress_bar=False
            )
            return [json.dumps(vector.tolist(), allow_nan=False) for vector in vectors]
        except (ImportError, OSError, RuntimeError, ValueError) as exc:
            raise EncoderUnavailable from exc

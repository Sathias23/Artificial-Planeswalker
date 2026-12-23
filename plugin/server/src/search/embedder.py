"""Process-lifetime fastembed embedder: bge-base-en-v1.5 -> 768-dim float32, persistent cache."""

import logging
import os
import threading
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
from numpy.typing import NDArray

from src.paths import fastembed_cache_dir
from src.search.errors import EmbeddingModelUnavailableError

if TYPE_CHECKING:
    from fastembed import TextEmbedding

logger = logging.getLogger(__name__)


def _load_text_embedding() -> type["TextEmbedding"]:
    """Import fastembed on first use and return its ``TextEmbedding`` class.

    Importing fastembed pulls in ONNX Runtime and tokenizers (~250 ms), so it happens here, when
    an :class:`Embedder` is actually built, rather than when this module — and through
    ``src.search`` the MCP server — is imported. Tests replace this function with one returning
    a fake, which is why the class is resolved through a call rather than a module attribute.
    """
    from fastembed import TextEmbedding

    # Typed local rather than a bare return: under pre-commit's ``--ignore-missing-imports``
    # mypy the imported class is ``Any``, and a bare ``return`` of it trips no-any-return.
    cls: type[TextEmbedding] = TextEmbedding
    return cls


# Single source of truth for downstream stories (2.2 schema / 2.3 builder import these — never
# hardcode the dimension or model name elsewhere). Both are folded into every card's content hash
# (``index_builder.content_hash``), so changing either re-embeds every card on the next plain
# build, and a ``card_vec`` declared with another dimension is recreated before that build.
MODEL_NAME = "BAAI/bge-base-en-v1.5"
EMBEDDING_DIM = 768

#: bge's retrieval instruction, prepended to a search *query* only (never to card text): bge v1.5
#: embeds a short query nearer the passages that answer it with this prefix than without it.
QUERY_INSTRUCTION = "Represent this sentence for searching relevant passages: "


def _resolve_cache_dir(cache_dir: str | None) -> str:
    """Resolve the persistent directory fastembed should cache its ONNX model in.

    Mirrors ``connection.py::_resolve_db_path``. Resolution order:

    1. An explicit ``cache_dir`` argument (tests pass ``tmp_path``).
    2. The ``FASTEMBED_CACHE_DIR`` env var (operator override; empty or whitespace-only is
       treated as unset).
    3. ``src.paths.fastembed_cache_dir()`` — ``fastembed_cache`` beside ``cards.db`` in the shared
       central OS data dir, so the ~210 MB model downloads once and is reused by every client.

    The result is **always** a concrete, persistent path; it never falls through to fastembed's
    volatile ``%TEMP%\\fastembed_cache`` default (the operational gotcha the RAG de-risk spike
    surfaced), forcing a re-download on every reboot/Temp cleanup.

    Args:
        cache_dir: Explicit cache directory, or ``None`` to derive from the environment.

    Returns:
        A filesystem path string suitable for ``TextEmbedding(cache_dir=...)``.
    """
    if cache_dir is not None:
        return cache_dir

    env_dir = (os.getenv("FASTEMBED_CACHE_DIR") or "").strip()
    if env_dir:
        return env_dir
    return str(fastembed_cache_dir())


class Embedder:
    """Thin synchronous embedding port over a fastembed ``TextEmbedding`` (bge-base-en-v1.5).

    Turns a string into a 768-dim ``float32`` numpy vector. This is the sibling of
    :class:`~src.search.connection.ConnectionFactory`, but with the **opposite** sharing model:
    a ``sqlite3`` connection is per-thread, whereas the ONNX model is thread-safe and read-only
    at inference (ONNX Runtime releases the GIL during native inference), so it is loaded **once
    per process** and shared across every thread. Loading is expensive (~3.6 s incl. first-run
    download); each subsequent embed is ~3 ms.

    Construct via :func:`get_embedder`, **never** directly in application code — direct
    construction reloads the model and defeats the singleton (the whole point of this story).
    Tests may construct it directly to pin a ``cache_dir``.

    The returned vector is the **raw** model output: fastembed already L2-normalizes bge
    embeddings, so it is *not* re-normalized here. Vectors are numpy arrays (not ``list[float]``)
    because the index builder serializes them via the buffer protocol
    (``sqlite_vec.serialize_float32``).

    Args:
        cache_dir: Explicit persistent cache directory. If ``None``, derived from the
            ``FASTEMBED_CACHE_DIR`` env var or the central ``src.paths.fastembed_cache_dir()``
            default (never fastembed's volatile Temp default).

    Raises:
        ValueError: If the resolved ``cache_dir`` path exists as a file rather than a directory
            (a configuration mistake, deliberately left unwrapped).
        EmbeddingModelUnavailableError: If fastembed (or ONNX Runtime) cannot be imported, the
            cache directory cannot be created, or the model cannot be loaded — fastembed raises
            ``ValueError("Could not load model … from any source.")`` when a first download has
            no network.

    Example:
        >>> emb = get_embedder()
        >>> vec = emb.encode("Lightning Bolt")
        >>> vec.shape, vec.dtype
        ((768,), dtype('float32'))
    """

    def __init__(self, cache_dir: str | None = None) -> None:
        self._cache_dir = _resolve_cache_dir(cache_dir)
        cache_path = Path(self._cache_dir)
        if cache_path.exists() and not cache_path.is_dir():
            raise ValueError(
                f"cache_dir={self._cache_dir!r} exists as a file, not a directory; "
                "set FASTEMBED_CACHE_DIR to a writable directory path"
            )
        # The "lazy boundary": both the fastembed import and the one-time model load happen here,
        # on the first get_embedder() call — never at module import.
        logger.info("Loading fastembed model %s (cache_dir=%s)", MODEL_NAME, self._cache_dir)
        try:
            # ImportError: fastembed / ONNX Runtime missing, or a Windows "DLL load failed".
            text_embedding = _load_text_embedding()
            # The model lazily downloads into this dir on first use; create it if absent.
            cache_path.mkdir(parents=True, exist_ok=True)
            self._model = text_embedding(model_name=MODEL_NAME, cache_dir=self._cache_dir)
        except (ImportError, OSError, ValueError, RuntimeError) as exc:
            raise EmbeddingModelUnavailableError(
                f"The embedding model {MODEL_NAME} could not be loaded: {exc}"
            ) from exc

    @property
    def dim(self) -> int:
        """Embedding dimensionality (768 for bge-base-en-v1.5)."""
        return EMBEDDING_DIM

    @property
    def model_name(self) -> str:
        """The fastembed model identifier this port loads."""
        return MODEL_NAME

    @property
    def cache_dir(self) -> str:
        """The resolved persistent cache directory the model loads from."""
        return self._cache_dir

    def encode(self, text: str) -> NDArray[np.float32]:
        """Embed a single string, as a document, into a 768-dim ``float32`` vector.

        Document side: no instruction is added. A search query goes through
        :meth:`encode_query` instead.

        Args:
            text: The text to embed (for a card this is composed upstream by the index builder
                as ``name + type_line + mana_cost + oracle_text + keywords``).

        Returns:
            A ``numpy.ndarray`` of shape ``(768,)`` and dtype ``float32`` — the raw, already
            L2-normalized bge embedding (do not re-normalize).

        Raises:
            ValueError: If ``text`` is empty.

        Example:
            >>> vec = get_embedder().encode("Lightning Bolt")
            >>> vec.shape, vec.dtype
            ((768,), dtype('float32'))
        """
        if not text:
            raise ValueError("text must be a non-empty string")
        # embed() is a generator yielding one ndarray per input; pass [text] and take the first.
        result = list(self._model.embed([text]))
        assert len(result) == 1, f"embed([text]) yielded {len(result)} vectors; expected 1"
        # asarray(dtype=float32) is a safety-net coercion that also gives mypy a concrete
        # NDArray return type (fastembed is stub-less, so .embed() is typed Any).
        vector: NDArray[np.float32] = np.asarray(result[0], dtype=np.float32)
        return vector

    def encode_query(self, text: str) -> NDArray[np.float32]:
        """Embed a search query: :data:`QUERY_INSTRUCTION` + ``text``, through :meth:`encode`.

        The query side of bge's asymmetric retrieval: card text is embedded as is (:meth:`encode`,
        :meth:`encode_batch`), a query with the model's search instruction in front.

        Args:
            text: The natural-language query (must be non-empty).

        Returns:
            A ``(768,)`` ``float32`` vector, already L2-normalized.

        Raises:
            ValueError: If ``text`` is empty.
        """
        if not text:
            raise ValueError("text must be a non-empty string")
        return self.encode(QUERY_INSTRUCTION + text)

    def encode_batch(self, texts: Sequence[str]) -> list[NDArray[np.float32]]:
        """Embed a batch of strings in a single fastembed pass, preserving input order.

        Used by the index builder to embed ~60k cards efficiently.

        Args:
            texts: The texts to embed, in the order results should be returned.

        Returns:
            One ``(768,)`` ``float32`` vector per input string, in input order.

        Example:
            >>> vecs = get_embedder().encode_batch(["Lightning Bolt", "Counterspell"])
            >>> len(vecs), vecs[0].shape
            (2, (768,))
        """
        vectors: list[NDArray[np.float32]] = [
            np.asarray(vec, dtype=np.float32) for vec in self._model.embed(texts)
        ]
        assert len(vectors) == len(texts), (
            f"fastembed embed() yielded {len(vectors)} vectors for {len(texts)} inputs"
        )
        return vectors


# --- Process-lifetime singleton ------------------------------------------------------------
# The model is shared across the whole process and every worker thread the search tools run on
# (``asyncio.to_thread``). This is the ONLY supported way to obtain an Embedder for build-time
# (the index builder) and serve-time (the search tools).
_embedder: Embedder | None = None
_lock = threading.Lock()


def get_embedder() -> Embedder:
    """Return the process-wide :class:`Embedder`, building it exactly once on first use.

    Uses double-checked locking so that concurrent first-use calls from worker threads
    cannot race two model loads. After the model is built, the fast path returns the cached
    instance without taking the lock. ``_embedder`` is assigned only after a successful build,
    so a failed construction never leaves a half-built singleton behind.

    Returns:
        The shared ``Embedder`` instance.

    Example:
        >>> emb = get_embedder()
        >>> emb is get_embedder()
        True
    """
    global _embedder
    if _embedder is None:  # fast path, no lock once built
        with _lock:
            if _embedder is None:  # re-check under lock
                _embedder = Embedder()
    return _embedder


def reset_embedder() -> None:
    """Clear the process-wide embedder singleton (test teardown / worker shutdown only).

    Analogous to :meth:`ConnectionFactory.close`. After this call the next :func:`get_embedder`
    rebuilds a fresh instance. Intended for test hygiene — a leaked singleton makes
    "constructed exactly once" assertions order-dependent and can carry a fake model into another
    test.
    """
    global _embedder
    with _lock:
        _embedder = None

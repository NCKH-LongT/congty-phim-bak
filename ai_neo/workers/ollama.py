"""Runtime limits shared by AI NEO's local Ollama requests."""

import os


def thread_options():
    """Give Ollama a bounded inference thread count for this request."""
    raw = os.environ.get("NEO_OLLAMA_THREADS", "4")
    try:
        count = int(raw)
    except ValueError as error:
        raise ValueError("NEO_OLLAMA_THREADS must be an integer from 1 to 128") from error
    if not 1 <= count <= 128:
        raise ValueError("NEO_OLLAMA_THREADS must be an integer from 1 to 128")
    return {"num_thread": count}

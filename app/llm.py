"""Thin wrapper around Ollama. Everything that talks to a model goes through here."""
import ollama

from . import config

_client = ollama.Client(host=config.OLLAMA_HOST)


def embed(text: str, kind: str = "query") -> list[float]:
    """Turn text into a vector using nomic-embed-text.

    nomic-embed-text works best when told what the text is:
    kind="document" for stored facts, kind="query" for the user's question.
    """
    prefix = "search_document: " if kind == "document" else "search_query: "
    resp = _client.embeddings(model=config.EMBED_MODEL, prompt=prefix + text)
    return resp["embedding"]


def chat(messages: list[dict], temperature: float = config.TEMPERATURE) -> str:
    """Send a list of {role, content} messages to the chat model, return the reply text."""
    resp = _client.chat(
        model=config.CHAT_MODEL,
        messages=messages,
        options={"temperature": temperature, "num_ctx": config.NUM_CTX},
    )
    return resp["message"]["content"].strip()

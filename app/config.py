"""All the settings you may want to change live in this one file."""
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
CHROMA_DIR = BASE_DIR / "chroma_db"
DB_PATH = BASE_DIR / "chat_history.sqlite"

# ---- Models (change the chat model here if answers are too slow) ----
CHAT_MODEL = "llama3.1:8b"          # fallback: "llama3.2:3b"
EMBED_MODEL = "nomic-embed-text"
OLLAMA_HOST = "http://localhost:11434"

# ---- Retrieval ----
COLLECTION = "sai_university"
TOP_K = 5                 # how many facts to hand to the LLM
# Chroma returns a cosine DISTANCE (0 = identical, bigger = less similar).
# A fact is considered "relevant" if distance <= RELEVANCE_MAX_DISTANCE.
# TUNE THIS with your test set. Lower = stricter (more refusals).
RELEVANCE_MAX_DISTANCE = 0.40
# A keyword hit (e.g. "dean", "bus") from the data's keywords field also
# counts as relevant, even if the vector distance is poor.
USE_KEYWORD_BOOST = True

# ---- Conversation ----
HISTORY_TURNS = 4         # how many past messages used for follow-ups
REWRITE_FOLLOWUPS = True  # turns "and its fee?" into a standalone question

# ---- LLM generation ----
TEMPERATURE = 0.1         # low = fewer invented details
NUM_CTX = 4096

NOT_FOUND_MESSAGE = (
    "I don't have that information in my verified data. "
    "Please contact the university administration office or check the official website."
)

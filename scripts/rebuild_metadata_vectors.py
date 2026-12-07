"""Build the optional local embedding index; no model download or real data access."""
from backend.app.search.engine import SearchEngine
from backend.app.search.smart import build_vector_index
from backend.app.search.vectors import configured_provider


def main() -> None:
    provider = configured_provider()
    if provider is None:
        raise SystemExit("Set DATACONTROL_EMBEDDING_URL and DATACONTROL_EMBEDDING_MODEL first.")
    count = build_vector_index(SearchEngine(), provider)
    print(f"Metadata vectors built: {count} assets")


if __name__ == "__main__":
    main()

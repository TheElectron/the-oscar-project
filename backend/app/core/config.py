from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    ollama_base_url: str = "http://localhost:11434"
    ollama_llm_model: str = "llama3.2:3b"
    ollama_embed_model: str = "embeddinggemma"
    chroma_persist_dir: str = "./data/chromadb"
    chroma_collection_name: str = "oscar_docs"
    frontend_origin: str = "http://localhost:5173"
    admin_password: str = "oscar"

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")


settings = Settings()

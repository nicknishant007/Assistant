from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    DATABASE_URL: str
    ASYNC_DB_POOL_SIZE: int = Field(default=5, ge=1)
    ASYNC_DB_MAX_OVERFLOW: int = Field(default=0, ge=0)
    ASYNC_DB_POOL_TIMEOUT_SECONDS: float = Field(default=30, gt=0)
    REDIS_MAX_CONNECTIONS: int = Field(default=100, ge=1)
    REDIS_SOCKET_TIMEOUT_SECONDS: float = Field(default=2, gt=0) ## ge= greater than
    CALENDAR_IO_MAX_CONCURRENCY: int = Field(default=16, ge=1) #gt = graeter than or eqaul
    CALENDAR_HTTP_TIMEOUT_SECONDS: float = Field(default=15, gt=0)
    LLM_MAX_CONCURRENCY: int = Field(default=20, ge=1)
    JWT_SECRET_KEY: str
    JWT_ALGORITHM: str
    ACCESS_TOKEN_EXPIRE_MINUTES: int
    # SPEECH TO TEXT CONFIGURATION
    STT_MAX_CONCURRENCY: int = Field(default=1,ge=1)
    STT_MODEL_SIZE: str = Field(default="base")
    STT_DEVICE: str = Field(default="cpu")
    STT_COMPUTE_TYPE: str = Field(default="int8")
   #STT_NUM_WORKERS=4  #no of audio file processed parllely
   #STT_CPU_THREADs=1  #see it work on same file but id we increase the no , they will parllely work on diffrent part of same audio file (reduce real latency)
    STT_PREPARED_MAX_CONCURRENCY = 2
    TTS_MAX_AUDIO_MB = 5
    # TEXT TO SPEECH CONFIGURATION
    TTS_MAX_CONCURRENCY: int = Field(default=5,ge=1)
    TTS_TIMEOUT_SECONDS: float = Field(default=30,gt=0)
    TTS_VOICE: str = Field(default="en-US-AriaNeural")
    # VOICE RESOURCE MANAGEMENT
    VOICE_MAX_CONCURRENCY: int = Field(default=10,ge=1)
    AUDIO_PROCESSING_MAX_CONCURRENCY: int = Field(default=2,ge=1)
    VOICE_MAX_AUDIO_MB: int = Field(default=25,ge=1)
    VOICE_MAX_DURATION_SECONDS: float = Field(default=120,gt=0)
    VOICE_UPLOAD_TIMEOUT_SECONDS: float = Field(default=60,gt=0)
    VOICE_UPLOAD_CHUNK_BYTES: int = Field(default=1024 * 1024,ge=4096)

    GOOGLE_CLIENT_ID: str
    GOOGLE_CLIENT_SECRET: str
    GOOGLE_REDIRECT_URI: str
    SESSION_SECRET_KEY: str
    GOOGLE_API_KEY: str
    MISTRAL_API_KEY: str
    MISTRAL_MODEL: str="mistral-small-latest"
    FRONTEND_URL:str ="http://localhost:3000"
    REDIS_URL:str
    NOTION_MCP_CLIENT_ID: str
    NOTION_MCP_CLIENT_SECRET: str |  None=None
    NOTION_REDIRECT_URI: str
    model_config = SettingsConfigDict(
        env_file=".env",
        extra="ignore"
    )


settings = Settings()

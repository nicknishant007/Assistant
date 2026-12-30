from pydantic import Field

from pydantic_settings import (
    BaseSettings,
    SettingsConfigDict
)


class Settings(BaseSettings):

    # ==========================================
    # DATABASE CONFIGURATION
    # ==========================================

    DATABASE_URL: str

    ASYNC_DB_POOL_SIZE: int = Field(
        default=75,
        ge=1
    )

    ASYNC_DB_MAX_OVERFLOW: int = Field(
        default=0,
        ge=0
    )

    ASYNC_DB_POOL_TIMEOUT_SECONDS: float = Field(
        default=30,
        gt=0
    )


    # ==========================================
    # REDIS CONFIGURATION
    # ==========================================

    REDIS_URL: str

    REDIS_MAX_CONNECTIONS: int = Field(
        default=100,
        ge=1
    )

    REDIS_SOCKET_TIMEOUT_SECONDS: float = Field(
        default=2,
        gt=0
    )


    # ==========================================
    # CALENDAR CONFIGURATION
    # ==========================================

    CALENDAR_IO_MAX_CONCURRENCY: int = Field(
        default=16,
        ge=1
    )

    CALENDAR_HTTP_TIMEOUT_SECONDS: float = Field(
        default=15,
        gt=0
    )


    # ==========================================
    # LLM CONFIGURATION
    # ==========================================

    LLM_MAX_CONCURRENCY: int = Field(
        default=20,
        ge=1
    )


    # Maximum execution time for one attempt.

    LLM_ATTEMPT_TIMEOUT_SECONDS: float = Field(
        default=15,
        gt=0,
        allow_inf_nan=False
    )


    # Includes the initial attempt.

    LLM_MAX_ATTEMPTS: int = Field(
        default=3,
        ge=1,
        le=5
    )


    # Initial exponential backoff delay.

    LLM_RETRY_BASE_SECONDS: float = Field(
        default=1,
        gt=0,
        allow_inf_nan=False
    )


    # Maximum locally calculated retry delay.

    LLM_RETRY_MAX_SECONDS: float = Field(
        default=8,
        gt=0,
        allow_inf_nan=False
    )


    # Do not wait longer than this for a
    # provider-requested retry delay.

    LLM_RETRY_AFTER_LIMIT_SECONDS: float = Field(
        default=15,
        gt=0,
        allow_inf_nan=False
    )


    # ==========================================
    # JWT CONFIGURATION
    # ==========================================

    JWT_SECRET_KEY: str

    JWT_ALGORITHM: str

    ACCESS_TOKEN_EXPIRE_MINUTES: int


    # ==========================================
    # SPEECH TO TEXT CONFIGURATION
    # ==========================================

    STT_MAX_CONCURRENCY: int = Field(
        default=1,
        ge=1
    )

    # Maximum recordings undergoing preparation,
    # waiting for inference or being transcribed.

    STT_PREPARED_MAX_CONCURRENCY: int = Field(
        default=2,
        ge=1
    )

    STT_MODEL_SIZE: str = Field(
        default="base"
    )

    STT_DEVICE: str = Field(
        default="cpu"
    )

    STT_COMPUTE_TYPE: str = Field(
        default="int8"
    )

    # Keep Whisper's default worker and CPU
    # thread configuration until benchmarking.


    # ==========================================
    # TEXT TO SPEECH CONFIGURATION
    # ==========================================

    TTS_MAX_CONCURRENCY: int = Field(
        default=5,
        ge=1
    )

    TTS_TIMEOUT_SECONDS: float = Field(
        default=30,
        gt=0
    )

    TTS_VOICE: str = Field(
        default="en-US-AriaNeural"
    )

    # Maximum generated MP3 size per response.

    TTS_MAX_AUDIO_MB: int = Field(
        default=5,
        ge=1
    )


    # ==========================================
    # VOICE RESOURCE MANAGEMENT
    # ==========================================

    VOICE_MAX_CONCURRENCY: int = Field(
        default=10,
        ge=1
    )

    AUDIO_PROCESSING_MAX_CONCURRENCY: int = Field(
        default=2,
        ge=1
    )

    VOICE_MAX_AUDIO_MB: int = Field(
        default=25,
        ge=1
    )

    VOICE_MAX_DURATION_SECONDS: float = Field(
        default=120,
        gt=0,
        allow_inf_nan=False
    )

    VOICE_UPLOAD_TIMEOUT_SECONDS: float = Field(
        default=60,
        gt=0
    )


    # ==========================================
    # GOOGLE CONFIGURATION
    # ==========================================

    GOOGLE_CLIENT_ID: str

    GOOGLE_CLIENT_SECRET: str

    GOOGLE_REDIRECT_URI: str

    GOOGLE_API_KEY: str


    # ==========================================
    # SESSION CONFIGURATION
    # ==========================================

    SESSION_SECRET_KEY: str


    # ==========================================
    # MISTRAL CONFIGURATION
    # ==========================================

    MISTRAL_API_KEY: str

    MISTRAL_MODEL: str = "mistral-small-latest"


    # ==========================================
    # FRONTEND CONFIGURATION
    # ==========================================

    FRONTEND_URL: str = "http://localhost:3000"


    # ==========================================
    # NOTION CONFIGURATION
    # ==========================================

    NOTION_MCP_CLIENT_ID: str

    NOTION_MCP_CLIENT_SECRET: str | None = None

    NOTION_REDIRECT_URI: str


    # ==========================================
    # ENVIRONMENT CONFIGURATION
    # ==========================================

    model_config = SettingsConfigDict(
        env_file=".env",
        extra="ignore"
    )


settings = Settings()



#STT_NUM_WORKERS=4  #no of audio file processed parllely
#STT_CPU_THREADs=1  #see it work on same file but id we increase the no , they will parllely work on diffrent part of same audio file (reduce real latency)
# Max thread that can run parllely depend on logical processors (suppose 10), u an build 100 thread but it will work cocurrently not parllely only 10 will run parllely
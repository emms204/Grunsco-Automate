"""Application settings and configuration."""
import os
from pathlib import Path
from typing import Optional
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""
    
    # OpenAI Configuration
    openai_api_key: str = ""  # Will be validated at runtime
    openai_model: str = "gpt-4.1-mini"
    
    # API Configuration
    api_title: str = "Review Classification & Response API"
    api_version: str = "1.0.0"
    api_prefix: str = "/api/v1"
    
    # Rate Limiting
    rate_limit_per_minute: int = 60
    rate_limit_per_hour: int = 1000
    
    # Caching
    cache_enabled: bool = True
    cache_ttl_seconds: int = 300  # 5 minutes
    
    # Monitoring
    enable_metrics: bool = True
    log_level: str = "INFO"
    
    # Database Configuration
    database_url: str = ""  # PostgreSQL connection URL
    
    class Config:
        # Look for .env in parent directory (grunsco/) and current directory (workflow1/)
        env_file = [
            str(Path(__file__).parent.parent.parent.parent / ".env"),  # ../.env (grunsco/.env)
            str(Path(__file__).parent.parent.parent / ".env"),  # .env (workflow1/.env)
            ".env"  # Current directory
        ]
        env_file_encoding = "utf-8"
        case_sensitive = False


# Global settings instance
settings = Settings()


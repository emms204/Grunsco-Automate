"""Main entry point for the FastAPI application."""
import uvicorn

from workflow1.main import app
from api.config.settings import settings

if __name__ == "__main__":
    uvicorn.run(
        "api.core.app:app",
        host="0.0.0.0",
        port=8000,
        reload=True,
        log_level=settings.log_level.lower()
    )


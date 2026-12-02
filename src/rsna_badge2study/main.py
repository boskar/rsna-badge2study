"""FastAPI application entry point."""

from contextlib import asynccontextmanager
from pathlib import Path
from collections.abc import AsyncIterator

import uvicorn
from fastapi import FastAPI
from fastapi.responses import FileResponse

from rsna_badge2study.database import initialize_database

_TEMPLATE_DIR = Path(__file__).parent / "templates"


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Initialize local persistence when the application starts."""
    initialize_database()
    yield


app = FastAPI(
    title="RSNA Badge2Study",
    description="QR intake and DICOM workflow management.",
    version="0.1.0",
    lifespan=lifespan,
)


@app.get("/", include_in_schema=False)
async def index() -> FileResponse:
    """Serve the QR scanner UI."""
    return FileResponse(_TEMPLATE_DIR / "index.html")


@app.get("/health", tags=["system"])
async def health() -> dict[str, str]:
    """Simple health-check endpoint."""
    return {"status": "ok"}


def main() -> None:
    """Run the development web server."""
    uvicorn.run("rsna_badge2study.main:app", host="127.0.0.1", port=8000, reload=True)


if __name__ == "__main__":
    main()

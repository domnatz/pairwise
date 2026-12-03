import json
from typing import Literal

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text

from pairwise.core.db import engine
from pairwise.core.settings import settings
from pairwise.features import auth, imports, reports, review, runs

app = FastAPI(title="Pairwise", version="0.1.0")

for feature in (auth, runs, imports, review, reports):
    app.include_router(feature.router)


@app.middleware("http")
async def request_policy(request: Request, call_next):
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        origin = request.headers.get("origin")
        if request.headers.get("sec-fetch-site") in {"cross-site", "same-site"} or (
            settings.public_origin and origin and origin != settings.public_origin
        ):
            return JSONResponse({"detail": "Cross-origin writes are unavailable."}, status_code=403)
    if request.headers.get("content-type", "").startswith("multipart/form-data"):
        size = request.headers.get("content-length")
        if size and size.isdecimal() and int(size) > settings.upload_bytes + 1024 * 1024:
            return JSONResponse(
                {"detail": "The source file exceeds the upload size limit."}, status_code=413
            )
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@app.get("/health", include_in_schema=False)
def health() -> dict[str, Literal["ok"]]:
    with engine.connect() as db:
        db.execute(text("select 1"))
    return {"status": "ok"}


if __name__ == "__main__":
    print(json.dumps(app.openapi(), indent=2))

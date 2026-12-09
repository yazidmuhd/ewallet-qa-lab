"""Wallet QA Lab: a small e-wallet API built as a system under test.

It contains four bugs planted on purpose (see docs/bugs/). The test suite in tests/
is designed to catch them.
"""
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.db import init_db
from app.routers import auth, remittance, transactions, transfers, wallets


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield


app = FastAPI(title="Wallet QA Lab", version="0.1.0", lifespan=lifespan)


@app.exception_handler(HTTPException)
async def http_error(_req: Request, exc: HTTPException):
    detail = exc.detail if isinstance(exc.detail, dict) else {"error": "HTTP_ERROR", "message": str(exc.detail)}
    return JSONResponse(status_code=exc.status_code, content=detail, headers=getattr(exc, "headers", None))


@app.exception_handler(RequestValidationError)
async def validation_error(_req: Request, exc: RequestValidationError):
    fields = [{"field": ".".join(str(p) for p in e["loc"][1:]), "issue": e["msg"]} for e in exc.errors()]
    return JSONResponse(status_code=422,
                        content={"error": "VALIDATION_ERROR", "message": "Request is invalid", "fields": fields})


@app.get("/health", tags=["health"])
def health():
    return {"status": "ok"}


for r in (auth.router, wallets.router, transfers.router, remittance.router, transactions.router):
    app.include_router(r)

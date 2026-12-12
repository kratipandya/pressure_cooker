"""FastAPI entry point. Run with `make start`."""

from fastapi import FastAPI

from pressure_cooker.api.routers import health

app = FastAPI(title="pressure_cooker")
app.include_router(health.router, prefix="/api")

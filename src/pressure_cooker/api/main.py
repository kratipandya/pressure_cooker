"""FastAPI entry point. Run with `make start`."""

from fastapi import FastAPI

from pressure_cooker.api.routers import foods, health, targets, tracker

app = FastAPI(title="pressure_cooker")
app.include_router(health.router, prefix="/api")
app.include_router(tracker.router, prefix="/api")
app.include_router(foods.router, prefix="/api")
app.include_router(targets.router, prefix="/api")

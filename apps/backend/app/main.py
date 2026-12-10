import importlib
import pkgutil

import structlog
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

import app.api.v1 as v1pkg
from app.core.config import get_settings

structlog.configure(processors=[structlog.processors.TimeStamper(fmt="iso"), structlog.processors.JSONRenderer()])
settings = get_settings()

app = FastAPI(title="Legacy Technology Risk Intelligence Platform", version="0.1.0")
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins.split(","),
                   allow_methods=["*"], allow_headers=["*"], allow_credentials=False)

# Auto-mount: every module app/api/v1/<name>.py exposing `router` is served at /api/v1/<name with _ -> ->.
# Agents add a module; nobody edits this file.
for mod in pkgutil.iter_modules(v1pkg.__path__):
    module = importlib.import_module(f"app.api.v1.{mod.name}")
    if hasattr(module, "router"):
        app.include_router(module.router, prefix=f"/api/v1/{mod.name.replace('_', '-')}", tags=[mod.name])

from fastapi import APIRouter

from app.api.v1.endpoints import (
    analytics,
    api_keys,
    auth,
    ci,
    comparisons,
    datasets,
    experiments,
    health,
    integrations,
    organizations,
    profiles,
    projects,
    runs,
    security,
)

router = APIRouter(prefix="/api/v1")
for module in (
    health,
    auth,
    organizations,
    api_keys,
    projects,
    datasets,
    profiles,
    runs,
    ci,
    experiments,
    comparisons,
    security,
    integrations,
    analytics,
):
    router.include_router(module.router)

import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.api import api_router
from app.core.config import settings
from app.core.correlation import CorrelationIdMiddleware
from app.core.rate_limit import RateLimitMiddleware, RequestBodySizeLimitMiddleware
from app.core.logger import setup_logging
from app.core.exceptions import global_exception_handler

setup_logging()

logger = logging.getLogger(__name__)


app = FastAPI(
    title=settings.PROJECT_NAME,
    version="1.0.0",
)


app.add_exception_handler(
    Exception,
    global_exception_handler,
)


app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.BACKEND_CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Request-ID", "Retry-After"],
)
app.add_middleware(RateLimitMiddleware)
app.add_middleware(RequestBodySizeLimitMiddleware)
app.add_middleware(CorrelationIdMiddleware)


app.include_router(
    api_router,
    prefix=settings.API_V1_STR,
)

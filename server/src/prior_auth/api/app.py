"""The web API."""

import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from prior_auth.access import people, sign_in_routes
from prior_auth.api.context import SESSION_COOKIE, Services, find_person, source_of
from prior_auth.api.fields import FIELDS
from prior_auth.api.uploads import Uploads
from prior_auth.audit import routes as activity
from prior_auth.checklists import library
from prior_auth.checklists import routes as checklists
from prior_auth.clinics import ehr as clinic_ehr
from prior_auth.clinics import routes as clinics
from prior_auth.config import Settings
from prior_auth.db import nobody, open_pool
from prior_auth.demo import sample_routes
from prior_auth.documents import routes as documents
from prior_auth.documents.files import DiskFiles
from prior_auth.migrate import WrongMode
from prior_auth.packages import routes as packages
from prior_auth.policies import routes as policies
from prior_auth.requests import background, searching, starting
from prior_auth.requests import outcome_routes as outcome
from prior_auth.requests import review_routes as review
from prior_auth.requests import routes as requests

log = logging.getLogger(__name__)

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def create_app(settings: Settings | None = None) -> FastAPI:
    chosen = settings or Settings()  # type: ignore[call-arg]

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        pool = open_pool(chosen.api_database)
        with nobody(pool) as conn:
            row = conn.execute("select mode from instance").fetchone()
        if not row or row["mode"] != chosen.mode:
            pool.close()
            raise WrongMode("The settings and the database disagree about demo or real.")
        app.state.services = Services(
            chosen, pool, DiskFiles(chosen.files_dir, chosen.app_keys / "file_keys")
        )
        yield
        pool.close()

    app = FastAPI(
        title="Prior Authorization", lifespan=lifespan, docs_url=None, redoc_url=None,
        openapi_url="/api/openapi.json" if chosen.mode == "demo" else None,
    )  # fmt: skip

    uploads = Uploads()

    async def answer(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        try:
            response = await call_next(request)
        except Exception as error:
            # Database errors can quote a patient's row, so only the kind of error is logged.
            log.error("%s on %s %s", type(error).__name__, request.method, request.url.path)
            response = JSONResponse({"detail": "Something went wrong. Nothing was saved."}, 500)
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.middleware("http")
    async def guard(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        # Another site cannot send this header, so it cannot act for someone who is signed in.
        if request.method not in SAFE_METHODS and request.headers.get("x-prior-auth") != "1":
            return JSONResponse({"detail": "This request did not come from the app."}, 403)
        # A form is read before the route checks who is asking, so files from strangers stop here.
        if request.headers.get("content-type", "").startswith("multipart/"):
            who = await run_in_threadpool(
                find_person,
                app.state.services,
                request.cookies.get(SESSION_COOKIE),
                source_of(request),
            )
            if not who:
                return JSONResponse({"detail": "Sign in to continue."}, 401)
            with uploads.place(who.id) as room:
                if not room:
                    busy = "Other files are still being added. Try again in a moment."
                    return JSONResponse({"detail": busy}, 503)
                return await answer(request, call_next)
        return await answer(request, call_next)

    @app.exception_handler(RequestValidationError)
    async def not_valid(request: Request, error: RequestValidationError) -> JSONResponse:
        # The default answer repeats what was typed, which could be a password or a patient's name.
        named = sorted({FIELDS[e["loc"][-1]] for e in error.errors() if e["loc"][-1] in FIELDS})
        if not named:
            return JSONResponse(
                {"detail": "Some details are not valid. Check them and try again."}, 422
            )
        return JSONResponse({"detail": f"Check these fields: {', '.join(named)}."}, 422)

    api = APIRouter(prefix="/api")
    for module in (
        sign_in_routes,
        people,
        clinics,
        clinic_ehr,
        requests,
        background,
        starting,
        searching,
        review,
        documents,
        packages,
        outcome,
        checklists,
        library,
        policies,
        activity,
    ):
        api.include_router(module.router)

    if chosen.mode == "demo":
        api.include_router(sample_routes.router)

    @api.get("/health")
    def health() -> dict[str, str]:
        with nobody(app.state.services.pool) as conn:
            conn.execute("select 1")
        return {"status": "ok"}

    app.include_router(api)
    return app

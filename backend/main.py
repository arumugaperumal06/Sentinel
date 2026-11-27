from contextlib import asynccontextmanager
from typing import Literal
from fastapi import FastAPI, Query
from pydantic import BaseModel, Field

from services.system_monitor import SystemMonitor
from services.process_monitor import ProcessMonitor 
from services.audit_logger import AuditLogger
from fastapi import HTTPException

from services.process_controller import (
    ProcessController,
    ProcessControlError
)

# Create one monitoring service for this application process.
monitor = SystemMonitor(sample_interval=1.0)
process_monitor = ProcessMonitor()
process_controller = ProcessController()
audit_logger = AuditLogger()


@asynccontextmanager
async def lifespan(app: FastAPI):

    # Startup: start both monitoring services.
    await monitor.start()
    await process_monitor.start()

    try:
        
        yield

    finally:
        # Shutdown: clean up both services.
        await process_monitor.stop()
        await monitor.stop()

# Create the FastAPI application.
app = FastAPI(
    title="Sentinel API",
    description="Remote Windows Laptop Monitoring and Control",
    version="0.1.0",
    lifespan=lifespan
)


@app.get("/health")
async def health_check():
    return {
        "status": "ok",
        "application": "Sentinel"
    }


@app.get("/system/metrics")
async def get_system_metrics():
    return monitor.get_metrics()

@app.get("/processes")
def get_processes(
    name: str | None = None,
    sort_by: Literal["memory", "name", "cpu"] = "memory",
    order: Literal["asc", "desc"] = "desc",
    limit: int | None = Query(default=None, ge=1, le=1000)
):
    return process_monitor.get_processes(
        name=name,
        sort_by=sort_by,
        order=order,
        limit=limit
    )

@app.get("/processes/tree")
def get_process_tree():
    return process_monitor.get_process_tree()

class GracefulCloseRequest(BaseModel):
    expected_create_time: float = Field(gt=0)
    confirm: bool



@app.post("/processes/{pid}/close")
def request_process_close(
    pid: int,
    request: GracefulCloseRequest
):
    action = "process.graceful_close"
    actor = "local-development"

    target = {
        "pid": pid
    }

    # Record the attempt before performing the operation.
    try:
        audit_logger.record_event(
            action=action,
            actor=actor,
            target=target,
            outcome="requested"
        )

    except OSError:
        raise HTTPException(
            status_code=503,
            detail="Audit logging unavailable. Operation not executed."
        )

    # Confirmation is mandatory.
    if not request.confirm:
        audit_logger.record_event(
            action=action,
            actor=actor,
            target=target,
            outcome="rejected",
            reason="Explicit confirmation was not provided"
        )

        raise HTTPException(
            status_code=400,
            detail="Explicit confirmation is required."
        )

    try:
        result = process_controller.request_graceful_close(
            pid=pid,
            expected_create_time=request.expected_create_time
        )

    except ProcessControlError as exc:

        audit_logger.record_event(
            action=action,
            actor=actor,
            target=target,
            outcome="rejected",
            reason=str(exc)
        )

        raise HTTPException(
            status_code=409,
            detail=str(exc)
        )

    # Record the outcome returned by the controller.
    try:
        audit_logger.record_event(
            action=action,
            actor=actor,
            target={
                "pid": pid,
                "process_name": result.get("process_name")
            },
            outcome=result["status"],
            reason=result.get("message")
        )

    except OSError:
        # The original request was already recorded.
        result["audit_warning"] = (
            "The operation was requested, but its final outcome "
            "could not be written to the audit log."
        )

    return result
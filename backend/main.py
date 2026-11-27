from contextlib import asynccontextmanager
from typing import Literal
from fastapi import FastAPI, Query


from services.system_monitor import SystemMonitor
from services.process_monitor import ProcessMonitor 

# Create one monitoring service for this application process.
monitor = SystemMonitor(sample_interval=1.0)
process_monitor = ProcessMonitor()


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
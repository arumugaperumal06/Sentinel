from contextlib import asynccontextmanager

from fastapi import FastAPI

from services.system_monitor import SystemMonitor


# Create one monitoring service for this application process.
monitor = SystemMonitor(sample_interval=1.0)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: begin collecting system metrics.
    await monitor.start()

    yield

    # Shutdown: stop the monitoring task.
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
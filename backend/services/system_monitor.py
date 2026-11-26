import asyncio
import time
from datetime import datetime, timezone
from typing import Any
from services.gpu_monitor import GPUMonitor

import psutil


class SystemMonitor:
    def __init__(self, sample_interval: float = 1.0):
        self.sample_interval = sample_interval
        self._task: asyncio.Task | None = None
        self.gpu_monitor = GPUMonitor(device_index=0)
        # Windows drive volumes we want to monitor.
        self.monitored_drives = ("C:\\", "D:\\", "E:\\")

        # Previous network readings for speed calculation.
        self._previous_network_counters = None
        self._previous_network_sample_time = None

        self._latest_metrics: dict[str, Any] = {
            "status": "starting",
            "sampled_at": None,
            "cpu": None,
            "memory": None,
            "disks": {},
            "network": {}
        }

    async def start(self):
        if self._task is not None and not self._task.done():
            return

        # Initialize CPU measurement.
        psutil.cpu_percent(interval=None)

        # Establish the initial network baseline.
        self._previous_network_counters = psutil.net_io_counters()
        self._previous_network_sample_time = time.monotonic()
        self.gpu_monitor.start()
        self._task = asyncio.create_task(self._collect_loop())
        
    async def _collect_loop(self):
        while True:
            await asyncio.sleep(self.sample_interval)

            # CPU and RAM
            cpu_percent = psutil.cpu_percent(interval=None)
            memory = psutil.virtual_memory()
            #GPU
            gpu_metrics = self.gpu_monitor.get_metrics()
            # Disk storage for C:, D: and E:
            disk_metrics = {}

            for drive in self.monitored_drives:
                drive_name = drive[:2]

                try:
                    usage = psutil.disk_usage(drive)

                    disk_metrics[drive_name] = {
                        "status": "ok",
                        "total_bytes": usage.total,
                        "used_bytes": usage.used,
                        "free_bytes": usage.free,
                        "usage_percent": usage.percent
                    }

                except OSError:
                    disk_metrics[drive_name] = {
                        "status": "unavailable"
                    }

            # Network throughput
            current_network = psutil.net_io_counters()
            current_sample_time = time.monotonic()

            upload_speed = None
            download_speed = None
            elapsed = None

            if current_network is not None:

                if (
                    self._previous_network_counters is not None
                    and self._previous_network_sample_time is not None
                ):
                    elapsed = (
                        current_sample_time
                        - self._previous_network_sample_time
                    )

                    if elapsed > 0:
                        upload_speed = max(
                            0,
                            current_network.bytes_sent
                            - self._previous_network_counters.bytes_sent
                        ) / elapsed

                        download_speed = max(
                            0,
                            current_network.bytes_recv
                            - self._previous_network_counters.bytes_recv
                        ) / elapsed

                self._previous_network_counters = current_network
                self._previous_network_sample_time = current_sample_time

                network_metrics = {
                    "status": (
                        "ok"
                        if upload_speed is not None
                        else "warming_up"
                    ),
                    "bytes_sent_total": current_network.bytes_sent,
                    "bytes_received_total": current_network.bytes_recv,
                    "upload_bytes_per_second": (
                        round(upload_speed, 2)
                        if upload_speed is not None else None
                    ),
                    "download_bytes_per_second": (
                        round(download_speed, 2)
                        if download_speed is not None else None
                    ),
                    "sample_interval_seconds": (
                        round(elapsed, 3) if elapsed is not None else None
                    )
                }

            else:
                network_metrics = {
                    "status": "unavailable"
                }

            # Publish the latest complete metrics snapshot.
            self._latest_metrics = {
                "status": "ok",
                "sampled_at": datetime.now(timezone.utc).isoformat(),

                "cpu": {
                    "usage_percent": cpu_percent,
                    "logical_cores": psutil.cpu_count(logical=True),
                    "physical_cores": psutil.cpu_count(logical=False)
                },

                "memory": {
                    "total_bytes": memory.total,
                    "available_bytes": memory.available,
                    "used_bytes": memory.used,
                    "usage_percent": memory.percent
                },

                "disks": disk_metrics,
                "network": network_metrics,
                "gpu": gpu_metrics
            }

    async def stop(self):
        if self._task is None:
            return

        self._task.cancel()
        self.gpu_monitor.stop()
        try:
            await self._task
        except asyncio.CancelledError:
            pass

        self._task = None

    def get_metrics(self):
        return self._latest_metrics.copy()
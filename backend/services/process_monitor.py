import asyncio
from datetime import datetime, timezone
from typing import Any

import psutil


class ProcessMonitor:

    def __init__(self, sample_interval: float = 1.0):
        self.sample_interval = sample_interval

        self._task: asyncio.Task | None = None

        self._logical_cpu_count = psutil.cpu_count(logical=True) or 1

        # Store Process objects to retain CPU sampling history.
        self._cpu_processes: dict[
            tuple[int, float], psutil.Process
        ] = {}

        # Latest process snapshot.
        self._latest_processes: list[dict[str, Any]] = []

        self._sampled_at = None
        self._last_error = None

    def _prime_cpu_baselines(self):
        """Initialize CPU sampling for existing processes."""

        baselines = {}

        for process in psutil.process_iter(
            attrs=["pid", "create_time"],
            ad_value=None
        ):
            try:
                info = process.info

                pid = info.get("pid")
                create_time = info.get("create_time")

                if pid is None or create_time is None:
                    continue

                # First CPU reading only initializes the baseline.
                process.cpu_percent(interval=None)

                baselines[(pid, create_time)] = process

            except (
                psutil.NoSuchProcess,
                psutil.AccessDenied,
                psutil.ZombieProcess
            ):
                continue

        return baselines

    async def start(self):

        if self._task is not None and not self._task.done():
            return

        # Run initial process enumeration outside the event loop.
        self._cpu_processes = await asyncio.to_thread(
            self._prime_cpu_baselines
        )

        self._task = asyncio.create_task(
            self._collect_loop()
        )

    def _collect_snapshot(self):
        """Collect one process snapshot and CPU measurements."""

        processes = []
        current_cpu_processes = {}

        for process in psutil.process_iter(
            attrs=[
                "pid",
                "ppid",
                "name",
                "status",
                "memory_info",
                "memory_percent",
                "create_time"
            ],
            ad_value=None
        ):

            try:
                info = process.info

                pid = info.get("pid")
                create_time = info.get("create_time")

                cpu_raw = None
                process_key = None

                if pid is not None and create_time is not None:

                    process_key = (pid, create_time)

                    previous_process = self._cpu_processes.get(
                        process_key
                    )

                    if previous_process is not None:

                        # Measure CPU since the previous sample.
                        try:
                            cpu_raw = previous_process.cpu_percent(
                                interval=None
                            )

                        except psutil.Error:
                            cpu_raw = None
                            previous_process = process

                            try:
                                previous_process.cpu_percent(
                                    interval=None
                                )
                            except psutil.Error:
                                pass

                    else:
                        # New process: establish its initial baseline.
                        previous_process = process

                        try:
                            previous_process.cpu_percent(
                                interval=None
                            )
                        except psutil.Error:
                            pass

                    current_cpu_processes[process_key] = previous_process

                memory_info = info.get("memory_info")
                memory_percent = info.get("memory_percent")

                # Normalize process CPU against total logical CPU capacity.
                cpu_normalized = (
                    round(cpu_raw / self._logical_cpu_count, 2)
                    if cpu_raw is not None else None
                )

                processes.append({
                    "pid": pid,
                    "ppid": info.get("ppid"),
                    "name": info.get("name") or "Unknown",
                    "status": info.get("status") or "unknown",

                    "cpu_percent_raw": (
                        round(cpu_raw, 2)
                        if cpu_raw is not None else None
                    ),

                    "cpu_percent": cpu_normalized,

                    "memory_rss_bytes": (
                        memory_info.rss
                        if memory_info is not None else None
                    ),

                    "memory_percent": (
                        round(memory_percent, 2)
                        if memory_percent is not None else None
                    ),

                    "create_time": create_time
                })

            except (
                psutil.NoSuchProcess,
                psutil.AccessDenied,
                psutil.ZombieProcess
            ):
                continue

        # Discard CPU baselines of processes no longer present.
        self._cpu_processes = current_cpu_processes

        return processes

    async def _collect_loop(self):

        while True:
            await asyncio.sleep(self.sample_interval)

            try:
                snapshot = await asyncio.to_thread(
                    self._collect_snapshot
                )

                self._latest_processes = snapshot

                self._sampled_at = datetime.now(
                    timezone.utc
                ).isoformat()

                self._last_error = None

            except Exception as exc:
                self._last_error = str(exc)

    async def stop(self):

        if self._task is None:
            return

        self._task.cancel()

        try:
            await self._task
        except asyncio.CancelledError:
            pass

        self._task = None
        self._cpu_processes.clear()

    def get_processes(
        self,
        name: str | None = None,
        sort_by: str = "memory",
        order: str = "desc",
        limit: int | None = None
    ):

        processes = list(self._latest_processes)

        # Partial, case-insensitive filtering.
        if name:
            search_term = name.casefold()

            processes = [
                process for process in processes
                if search_term in process["name"].casefold()
            ]

        sort_keys = {
            "memory": lambda p: p["memory_rss_bytes"],
            "cpu": lambda p: p["cpu_percent"],
            "name": lambda p: p["name"].casefold()
        }

        key_function = sort_keys[sort_by]

        # Keep unavailable CPU readings at the bottom.
        available = [
            p for p in processes
            if key_function(p) is not None
        ]

        unavailable = [
            p for p in processes
            if key_function(p) is None
        ]

        available.sort(
            key=key_function,
            reverse=(order == "desc")
        )

        processes = available + unavailable

        total_matching = len(processes)
        if limit is not None:
            processes = processes[:limit]

        status = (
            "starting" if self._sampled_at is None
            else "degraded" if self._last_error
            else "ok"
        )

        response = {
            "status": status,
            "sampled_at": self._sampled_at,
            "total_matching": total_matching,
            "returned": len(processes),
            "sort_by": sort_by,
            "order": order,
            "limit": limit,
            "processes": processes
        }

        if self._last_error:
            response["last_error"] = self._last_error

        return response
    
    def get_process_tree(self):

        nodes = {}

        # Create a node for every collected process.
        for process in self._latest_processes:
            pid = process.get("pid")

            if pid is None:
                continue

            nodes[pid] = {
                **process,
                "children": []
            }

        roots = []

        # Connect each process to its parent.
        for pid, node in nodes.items():

            parent_pid = node.get("ppid")
            parent = nodes.get(parent_pid)

            if parent is not None and parent_pid != pid:
                parent["children"].append(node)
            else:
                roots.append(node)

        return {
            "status": (
                "ok" if self._sampled_at is not None else "starting"
            ),
            "sampled_at": self._sampled_at,
            "total_processes": len(nodes),
            "root_processes": len(roots),
            "processes": roots
        }
import psutil


class ProcessMonitor:

    def get_processes(
    self,
    name: str | None = None,
    sort_by: str = "memory",
    order: str = "desc",
    limit: int = 100
):
        processes = []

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

                process_name = info.get("name") or "Unknown"

                # Partial, case-insensitive name filtering.
                if name and name.casefold() not in process_name.casefold():
                    continue

                memory_info = info.get("memory_info")
                memory_percent = info.get("memory_percent")

                processes.append({
                    "pid": info.get("pid"),
                    "ppid": info.get("ppid"),
                    "name": process_name,
                    "status": info.get("status") or "unknown",

                    "memory_rss_bytes": (
                        memory_info.rss if memory_info else None
                    ),

                    "memory_percent": (
                        round(memory_percent, 2)
                        if memory_percent is not None else None
                    ),

                    "create_time": info.get("create_time")
                })

            except (
                psutil.NoSuchProcess,
                psutil.AccessDenied,
                psutil.ZombieProcess
            ):
                continue

        # Choose the sorting field.
        sort_keys = {
            "memory": lambda p: p["memory_rss_bytes"] or 0,
            "name": lambda p: p["name"].casefold()
        }

        processes.sort(
            key=sort_keys[sort_by],
            reverse=(order == "desc")
        )

        total_matching = len(processes)
        processes = processes[:limit]

        return {
            "status": "ok",
            "total_matching": total_matching,
            "returned": len(processes),
            "sort_by": sort_by,
            "order": order,
            "limit": limit,
            "processes": processes
        }
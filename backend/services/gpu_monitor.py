import pynvml


class GPUMonitor:

    def __init__(self, device_index: int = 0):
        self.device_index = device_index
        self._handle = None
        self._initialized = False
        self._error = None

    def start(self):
        if self._handle is not None:
            return

        try:
            pynvml.nvmlInit()
            self._initialized = True

            self._handle = pynvml.nvmlDeviceGetHandleByIndex(
                self.device_index
            )

            self._error = None

        except pynvml.NVMLError as exc:
            self._error = str(exc)
            self._handle = None

            if self._initialized:
                try:
                    pynvml.nvmlShutdown()
                except pynvml.NVMLError:
                    pass

                self._initialized = False

    def get_metrics(self):

        if self._handle is None:
            return {
                "status": "unavailable",
                "reason": self._error or "GPU monitor not initialized"
            }

        try:
            # GPU identification
            name = pynvml.nvmlDeviceGetName(self._handle)

            if isinstance(name, bytes):
                name = name.decode("utf-8", errors="replace")

            # GPU utilization
            utilization = pynvml.nvmlDeviceGetUtilizationRates(
                self._handle
            )

            # GPU memory
            memory = pynvml.nvmlDeviceGetMemoryInfo(self._handle)

            memory_percent = (
                (memory.used / memory.total) * 100
                if memory.total else 0
            )

            # GPU temperature
            temperature = pynvml.nvmlDeviceGetTemperature(
                self._handle,
                pynvml.NVML_TEMPERATURE_GPU
            )

        except pynvml.NVMLError as exc:
            return {
                "status": "unavailable",
                "reason": str(exc)
            }

        # Power information may not be supported on every GPU.
        try:
            power_draw = (
                pynvml.nvmlDeviceGetPowerUsage(self._handle) / 1000
            )
        except pynvml.NVMLError:
            power_draw = None

        try:
            power_limit = (
                pynvml.nvmlDeviceGetPowerManagementLimit(self._handle) / 1000
            )
        except pynvml.NVMLError:
            power_limit = None

        return {
            "status": "ok",
            "name": name,
            "utilization_percent": utilization.gpu,
            "temperature_celsius": temperature,

            "memory": {
                "total_bytes": memory.total,
                "used_bytes": memory.used,
                "free_bytes": memory.free,
                "usage_percent": round(memory_percent, 2)
            },

            "power": {
                "draw_watts": (
                    round(power_draw, 2)
                    if power_draw is not None else None
                ),
                "limit_watts": (
                    round(power_limit, 2)
                    if power_limit is not None else None
                )
            }
        }

    def stop(self):
        if not self._initialized:
            return

        try:
            pynvml.nvmlShutdown()
        finally:
            self._initialized = False
            self._handle = None
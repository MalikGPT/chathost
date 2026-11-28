"""Adapter contract + supervisor. Each platform adapter lives in its own module and can be changed independently."""
import asyncio, time

# Honest implementation status shown in the dashboard / API.
STATUS_LABELS = ["working_tested_live", "implemented_untested_live", "awaiting_credentials", "requires_permissions",
                 "requires_external_adapter", "not_supported"]

class Adapter:
    platform = ""
    status_label = "implemented_untested_live"   # what we can truthfully say about this module
    notes = ""                                   # limitations, shown in the dashboard
    ended_retry = 5                              # seconds to wait before reconnecting after a clean close
    fields = []                                  # config fields: {"key","label","secret":bool,"placeholder"}
    def __init__(self, emit, config: dict, secrets: dict, log):
        self.emit, self.config, self.secrets, self.log = emit, config, secrets, log
        self.state = "disconnected"              # disconnected | connecting | connected | error | live_ended
        self.error = ""
        self.received = 0                        # real messages received by this adapter
        self.connected_at = 0.0
        self.last_message_at = 0.0
        self._task = None

    # -- to be implemented by subclasses: run until cancelled; raise on failure; call self.connected() once really connected
    async def run(self): raise NotImplementedError

    def connected(self): self.state, self.error, self.connected_at = "connected", "", time.time()
    def push(self, **msg):
        self.received += 1; self.last_message_at = time.time()
        self.emit({"platform": self.platform, **msg})

    # -- supervision with exponential backoff ----------------------------------------------------------------------
    async def supervise(self):
        delay = 2
        while True:
            self.state = "connecting"
            try:
                await self.run()
                self.state = "live_ended"; self.error = "stream ended / chat closed; will retry"
                delay = self.ended_retry                                  # stream restarts are picked up by this retry
            except asyncio.CancelledError:
                self.state = "disconnected"; raise
            except NotConfigured as e:
                self.state, self.error = "error", str(e); self.log("warn", self.platform, str(e)); return   # no retry loop for config problems
            except Exception as e:
                self.state, self.error = "error", f"{type(e).__name__}: {e}"[:300]
                self.log("error", self.platform, self.error)
            if self.connected_at and time.time() - self.connected_at > 60: delay = 2   # was healthy: reset backoff
            await asyncio.sleep(delay); delay = min(delay * 2, 120)

    def start(self):
        self.state = "connecting"
        if not self._task or self._task.done(): self._task = asyncio.ensure_future(self.supervise())
    async def stop(self):
        if self._task:
            self._task.cancel()
            try: await self._task
            except (asyncio.CancelledError, Exception): pass
        self._task, self.state, self.connected_at = None, "disconnected", 0.0

    def info(self):
        return {"platform": self.platform, "state": self.state, "error": self.error, "received": self.received,
                "connected_at": self.connected_at, "last_message_at": self.last_message_at}

class NotConfigured(Exception): pass

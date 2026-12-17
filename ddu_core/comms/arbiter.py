"""Dual-path failover: CAN primary, UDP fallback.

  CAN --(no valid CAN frame for > 350 ms)--> UDP
  UDP --(CAN received continuously for > 500 ms)--> CAN

"Continuously" = no inter-frame gap longer than CAN_STREAK_GAP_S (100 ms);
at 60 Hz a healthy link has ~16 ms gaps.
"""
from __future__ import annotations

import logging
import threading
import time
from typing import Optional

import config
from comms.telemetry_model import Snapshot, TelemetryChannel

log = logging.getLogger("ddu.arbiter")

CAN, UDP, DEMO = "CAN", "UDP", "DEMO"


class TelemetryArbiter(threading.Thread):
    def __init__(self, can_ch: TelemetryChannel, udp_ch: TelemetryChannel,
                 stop: threading.Event, can_enabled: bool = True, clock=time.monotonic,
                 timeout=config.CAN_TIMEOUT_S, restore=config.CAN_RESTORE_S,
                 stale=config.STALE_S, fallback_name: str = UDP):
        super().__init__(name="arbiter", daemon=True)
        self.can, self.udp, self.stop = can_ch, udp_ch, stop
        self.can_enabled = can_enabled
        self.clock = clock
        self.timeout, self.restore, self.stale_s = timeout, restore, stale
        # With CAN disabled the second channel is the only source. It is UDP,
        # or the on-Pi synthetic car in demo mode (fallback_name=DEMO).
        self.active = CAN if can_enabled else fallback_name
        self.switches = 0
        self._t_start = clock()

    def evaluate(self, now: Optional[float] = None) -> str:
        now = self.clock() if now is None else now
        if not self.can_enabled:
            return self.active
        if self.active == CAN:
            # Give CAN a fair chance after boot before declaring it dead.
            silent = now - max(self.can.last_rx, self._t_start)
            if silent > self.timeout:
                log.warning("CAN link timeout. Switching to UDP fallback.")
                self.active = UDP
                self.switches += 1
        elif self.can.healthy_for(now) > self.restore:
            log.info("CAN connection restored. Resuming primary CAN path.")
            self.active = CAN
            self.switches += 1
        return self.active

    def snapshot(self, now: Optional[float] = None) -> Snapshot:
        now = self.clock() if now is None else now
        ch = self.can if self.active == CAN else self.udp
        data = ch.latest
        age = ch.age(now)
        return Snapshot(data=data, source=self.active, age=age,
                        stale=data is None or age > self.stale_s)

    def run(self) -> None:
        while not self.stop.wait(0.01):   # 100 Hz supervision
            self.evaluate()

"""Contract specs. We trade the *micro* contracts so a $300 risk budget can be
sized in whole contracts (a full NQ point is $20, a micro MNQ point is $2)."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Instrument:
    key: str            # our name
    yahoo: str          # Yahoo Finance continuous-contract symbol
    contract: str       # contract we size and "trade"
    point_value: float  # $ per 1.0 price move per contract
    tick: float         # minimum price increment
    commission: float   # $ per contract per side (broker + exchange fees)
    slip_ticks: float   # adverse ticks per market fill (entry, time/signal exit)
    stop_slip_ticks: float  # adverse ticks on stop fills (fast markets run through stops)
    open_hour: int      # ET hour of the bar containing the main session open
    flat_hour: int      # ET hour whose bar close ends intraday trades

    def slip(self) -> float:
        return self.tick * self.slip_ticks

    def stop_slip(self) -> float:
        return self.tick * self.stop_slip_ticks


NQ = Instrument("NQ", "NQ=F", "MNQ", 2.0, 0.25, 0.85, 1, 2, open_hour=9, flat_hour=15)
GC = Instrument("GC", "GC=F", "MGC", 10.0, 0.10, 0.85, 1, 2, open_hour=8, flat_hour=13)

INSTRUMENTS = {i.key: i for i in (NQ, GC)}

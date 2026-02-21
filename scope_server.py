"""
MCP server exposing Keysight MSOX2024A oscilloscope controls.
Run via:  .venv/bin/python scope_server.py
Add to Claude Code:  claude mcp add scope -- /path/to/.venv/bin/python /path/to/scope_server.py
"""
import base64
from typing import Literal

from fastmcp import FastMCP
from mcp.types import ImageContent

from scope import Scope

mcp = FastMCP("msox2024a", instructions=(
    "Tools for controlling a Keysight MSOX2024A oscilloscope over Ethernet. "
    "Use scope_state to understand current configuration before making changes. "
    "Use scope_measure for quick scalar readings. "
    "Use scope_waveform to capture time/voltage data for detailed analysis. "
    "Use scope_screenshot to visually confirm what the scope is displaying."
))

_scope: Scope | None = None


def get_scope() -> Scope:
    global _scope
    if _scope is None:
        _scope = Scope()
    return _scope


# ------------------------------------------------------------------ connection

@mcp.tool()
def scope_idn() -> str:
    """Return the scope's identification string to verify connectivity."""
    return get_scope().idn()


# ------------------------------------------------------------------ acquisition control

@mcp.tool()
def scope_run() -> str:
    """Start continuous acquisition (free-run mode)."""
    get_scope().run()
    return "Running"


@mcp.tool()
def scope_stop() -> str:
    """Stop acquisition and freeze the current waveform display."""
    get_scope().stop()
    return "Stopped"


@mcp.tool()
def scope_single() -> str:
    """Arm scope for a single acquisition trigger, then stop."""
    get_scope().single()
    return "Waiting for single trigger"


@mcp.tool()
def scope_autoscale() -> str:
    """
    Auto-configure all active channels, timebase, and trigger for best display.
    Use this when you don't know the signal characteristics yet.
    """
    get_scope().autoscale()
    return "Autoscale complete"


# ------------------------------------------------------------------ timebase

@mcp.tool()
def scope_set_timebase(scale_s_per_div: float, delay_s: float = 0.0) -> str:
    """
    Set the horizontal timebase.

    Args:
        scale_s_per_div: Time per division in seconds (e.g. 0.001 = 1 ms/div).
                         Common values: 1e-9, 10e-9, 100e-9, 1e-6, 10e-6,
                         100e-6, 1e-3, 10e-3, 100e-3, 1.0
        delay_s: Horizontal delay from trigger in seconds (default 0).
    """
    scope = get_scope()
    scope.set_timebase(scale_s_per_div)
    if delay_s != 0.0:
        scope.set_timebase_delay(delay_s)
    return f"Timebase set to {scale_s_per_div} s/div, delay {delay_s} s"


# ------------------------------------------------------------------ channels

@mcp.tool()
def scope_set_channel(
    channel: Literal[1, 2, 3, 4],
    scale_v_per_div: float | None = None,
    offset_v: float | None = None,
    coupling: Literal["AC", "DC", "GND"] | None = None,
    enabled: bool | None = None,
    bwlimit: bool | None = None,
) -> str:
    """
    Configure a channel's vertical settings.

    Args:
        channel: Channel number 1-4.
        scale_v_per_div: Volts per division (e.g. 0.5, 1.0, 2.0).
        offset_v: Vertical offset in volts.
        coupling: AC, DC, or GND.
        enabled: True to display, False to hide.
        bwlimit: True to enable 20 MHz bandwidth limit (reduces noise).
    """
    get_scope().set_channel(
        channel,
        scale=scale_v_per_div,
        offset=offset_v,
        coupling=coupling,
        enabled=enabled,
        bwlimit=bwlimit,
    )
    parts = []
    if scale_v_per_div is not None:
        parts.append(f"scale={scale_v_per_div} V/div")
    if offset_v is not None:
        parts.append(f"offset={offset_v} V")
    if coupling is not None:
        parts.append(f"coupling={coupling}")
    if enabled is not None:
        parts.append(f"enabled={enabled}")
    if bwlimit is not None:
        parts.append(f"bwlimit={bwlimit}")
    return f"CH{channel}: {', '.join(parts)}"


# ------------------------------------------------------------------ trigger

@mcp.tool()
def scope_set_trigger(
    source_channel: Literal[1, 2, 3, 4],
    level_v: float,
    slope: Literal["positive", "negative", "either"] = "positive",
) -> str:
    """
    Configure the edge trigger.

    Args:
        source_channel: Which channel to trigger on.
        level_v: Trigger voltage threshold in volts.
        slope: Trigger on rising (positive), falling (negative), or either edge.
    """
    get_scope().set_trigger(source_channel, level_v, slope)
    return f"Trigger: CH{source_channel} {slope} edge at {level_v} V"


# ------------------------------------------------------------------ measurements

@mcp.tool()
def scope_measure(
    channel: Literal[1, 2, 3, 4],
    parameter: Literal[
        "frequency", "period", "vpp", "vrms", "vmax", "vmin",
        "vaverage", "duty", "rise", "fall", "overshoot", "preshoot", "width"
    ],
) -> str:
    """
    Return a single automated measurement from the scope.

    Args:
        channel: Source channel (1-4).
        parameter:
            frequency  – signal frequency in Hz
            period     – signal period in seconds
            vpp        – peak-to-peak voltage
            vrms       – RMS voltage
            vmax       – maximum voltage
            vmin       – minimum voltage
            vaverage   – average voltage
            duty       – duty cycle in percent
            rise       – rise time (10%→90%)
            fall       – fall time (90%→10%)
            overshoot  – overshoot percentage
            preshoot   – preshoot percentage
            width      – positive pulse width in seconds

    Returns a float or 'no_signal' if the scope can't make the measurement.
    """
    result = get_scope().measure(channel, parameter)
    if result == "no_signal":
        return f"CH{channel} {parameter}: no signal / cannot measure"
    return f"CH{channel} {parameter}: {result}"


@mcp.tool()
def scope_measure_all(channel: Literal[1, 2, 3, 4]) -> dict:
    """
    Return all automated measurements for a channel at once.
    Useful for a quick full characterization of a signal.

    Args:
        channel: Source channel (1-4).
    """
    return get_scope().measure_all(channel)


# ------------------------------------------------------------------ waveform

@mcp.tool()
def scope_waveform(
    channel: Literal[1, 2, 3, 4],
    max_points: int = 1000,
) -> dict:
    """
    Download digitized waveform data from the scope.

    Returns time_s[] and voltage_v[] arrays plus statistics (min/max/mean/rms).
    Use this when you need to analyse the actual waveform numerically.

    Args:
        channel: Source channel (1-4).
        max_points: Number of samples to retrieve (default 1000, max ~62500).
    """
    return get_scope().get_waveform(channel, max_points)


# ------------------------------------------------------------------ screenshot

@mcp.tool()
def scope_screenshot() -> ImageContent:
    """
    Capture a PNG screenshot of the scope display.
    Use this to visually verify waveforms, measurements, and settings.
    """
    png_bytes = get_scope().screenshot()
    return ImageContent(
        type="image",
        data=base64.b64encode(png_bytes).decode(),
        mimeType="image/png",
    )


# ------------------------------------------------------------------ state

@mcp.tool()
def scope_state() -> dict:
    """
    Return a complete snapshot of the scope's current configuration:
    timebase, trigger, and all four channel settings.
    Call this first when debugging unexpected behaviour.
    """
    return get_scope().get_state()


# ------------------------------------------------------------------ entry point

if __name__ == "__main__":
    mcp.run()

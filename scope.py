"""
Low-level PyVISA wrapper for the Keysight/Agilent MSOX2024A oscilloscope.
All SCPI commands live here; scope_server.py exposes them as MCP tools.
"""
import numpy as np
import pyvisa

SCOPE_IP = "10.42.0.190"
RESOURCE_STRING = f"TCPIP0::{SCOPE_IP}::inst0::INSTR"

# 9.9E+37 is Keysight's sentinel for "no measurement / out of range"
NO_MEASUREMENT = 9.9e37
NO_MEASUREMENT_THRESHOLD = 9.0e37


class Scope:
    def __init__(self, ip: str = SCOPE_IP, timeout_ms: int = 10_000):
        rm = pyvisa.ResourceManager("@py")
        self.inst = rm.open_resource(f"TCPIP0::{ip}::inst0::INSTR")
        self.inst.timeout = timeout_ms
        self.inst.read_termination = "\n"
        self.inst.write_termination = "\n"

    # ------------------------------------------------------------------ basics

    def query(self, cmd: str) -> str:
        return self.inst.query(cmd).strip()

    def write(self, cmd: str) -> None:
        if cmd.strip():
            self.inst.write(cmd)

    def idn(self) -> str:
        return self.query("*IDN?")

    def reset(self) -> None:
        self.write("*RST")
        self.write("*CLS")

    # ---------------------------------------------------------- acquisition

    def run(self) -> None:
        self.write(":RUN")

    def stop(self) -> None:
        self.write(":STOP")

    def single(self) -> None:
        self.write(":SINGle")

    def autoscale(self) -> None:
        self.write(":AUToscale")

    # ---------------------------------------------------------- timebase

    def set_timebase(self, scale: float) -> None:
        """Set time/div in seconds."""
        self.write(f":TIMebase:SCALe {scale}")

    def set_timebase_delay(self, delay: float) -> None:
        """Set horizontal delay in seconds."""
        self.write(f":TIMebase:DELay {delay}")

    def get_timebase(self) -> dict:
        return {
            "scale_s_per_div": float(self.query(":TIMebase:SCALe?")),
            "delay_s": float(self.query(":TIMebase:DELay?")),
            "mode": self.query(":TIMebase:MODE?"),
        }

    # ---------------------------------------------------------- channels

    def set_channel(
        self,
        channel: int,
        scale: float | None = None,
        offset: float | None = None,
        coupling: str | None = None,
        enabled: bool | None = None,
        bwlimit: bool | None = None,
    ) -> None:
        """Configure a channel. scale=V/div, offset=V, coupling=AC|DC|GND."""
        ch = f"CHANnel{channel}"
        if scale is not None:
            self.write(f":{ch}:SCALe {scale}")
        if offset is not None:
            self.write(f":{ch}:OFFSet {offset}")
        if coupling is not None:
            self.write(f":{ch}:COUPling {coupling.upper()}")
        if enabled is not None:
            self.write(f":{ch}:DISPlay {'ON' if enabled else 'OFF'}")
        if bwlimit is not None:
            self.write(f":{ch}:BWLimit {'ON' if bwlimit else 'OFF'}")

    def get_channel(self, channel: int) -> dict:
        ch = f"CHANnel{channel}"
        return {
            "channel": channel,
            "scale_v_per_div": float(self.query(f":{ch}:SCALe?")),
            "offset_v": float(self.query(f":{ch}:OFFSet?")),
            "coupling": self.query(f":{ch}:COUPling?"),
            "display": self.query(f":{ch}:DISPlay?"),
            "bwlimit": self.query(f":{ch}:BWLimit?"),
        }

    # ---------------------------------------------------------- trigger

    def set_trigger(
        self,
        source: int,
        level: float,
        slope: str = "positive",
        mode: str = "edge",
    ) -> None:
        """Configure edge trigger. slope: positive|negative|either."""
        slope_map = {
            "positive": "POSitive",
            "negative": "NEGative",
            "either": "EITHer",
        }
        # Set mode first so the scope transitions out of any serial bus mode
        self.write(f":TRIGger:MODE {mode.upper()}")
        if mode.lower() == "edge":
            # Source before level — scope validates level against source's scale
            self.write(f":TRIGger:EDGE:SOURce CHANnel{source}")
            self.write(f":TRIGger:EDGE:SLOPe {slope_map.get(slope.lower(), 'POSitive')}")
            self.write(f":TRIGger:EDGE:LEVel {level}")

    def get_trigger(self) -> dict:
        return {
            "mode": self.query(":TRIGger:MODE?"),
            "source": self.query(":TRIGger:EDGE:SOURce?"),
            "level_v": float(self.query(":TRIGger:EDGE:LEVel?")),
            "slope": self.query(":TRIGger:EDGE:SLOPe?"),
            "sweep": self.query(":TRIGger:SWEep?"),
        }

    # ---------------------------------------------------------- measurements

    PARAMETERS = {
        "frequency": ":MEASure:FREQuency?",
        "period": ":MEASure:PERiod?",
        "vpp": ":MEASure:VPP?",
        "vrms": ":MEASure:VRMS?",
        "vmax": ":MEASure:VMAX?",
        "vmin": ":MEASure:VMIN?",
        "vaverage": ":MEASure:VAVerage?",
        "duty": ":MEASure:DUTYcycle?",
        "rise": ":MEASure:RISetime?",
        "fall": ":MEASure:FALLtime?",
        "overshoot": ":MEASure:OVERshoot?",
        "preshoot": ":MEASure:PREShoot?",
        "width": ":MEASure:PWIDth?",
    }

    def measure(self, channel: int, parameter: str) -> float | str:
        """
        Return a single measurement from the specified channel.
        parameter: frequency|period|vpp|vrms|vmax|vmin|vaverage|duty|rise|fall|
                   overshoot|preshoot|width
        Returns float, or 'no_signal' if the scope can't measure.
        """
        key = parameter.lower()
        if key not in self.PARAMETERS:
            raise ValueError(
                f"Unknown parameter '{parameter}'. "
                f"Valid options: {sorted(self.PARAMETERS)}"
            )
        cmd = self.PARAMETERS[key] + f" CHANnel{channel}"
        raw = self.query(cmd)
        try:
            value = float(raw)
            if value > NO_MEASUREMENT_THRESHOLD:
                return "no_signal"
            return value
        except ValueError:
            return raw

    def measure_all(self, channel: int) -> dict:
        """Return all available measurements for a channel in one call."""
        results = {}
        for param in self.PARAMETERS:
            try:
                results[param] = self.measure(channel, param)
            except Exception as e:
                results[param] = f"error: {e}"
        return results

    # ---------------------------------------------------------- waveform

    def get_waveform(self, channel: int, max_points: int = 1000) -> dict:
        """
        Download waveform data from the scope.
        Returns time (s) and voltage (V) arrays plus statistics.
        max_points: number of points to request (scope will interpolate/decimate).
        """
        ch = f"CHANnel{channel}"
        self.write(f":WAVeform:SOURce {ch}")
        self.write(":WAVeform:FORMat BYTE")
        self.write(":WAVeform:UNSigned 0")
        self.write(f":WAVeform:POINts:MODE NORMal")
        self.write(f":WAVeform:POINts {max_points}")

        preamble = self.query(":WAVeform:PREamble?")
        parts = preamble.split(",")
        x_inc = float(parts[4])
        x_orig = float(parts[5])
        x_ref = float(parts[6])
        y_inc = float(parts[7])
        y_orig = float(parts[8])
        y_ref = float(parts[9])

        self.inst.write(":WAVeform:DATA?")
        raw = self._read_ieee_block()

        samples = np.frombuffer(raw, dtype=np.int8).astype(np.float64)
        voltages = (samples - y_ref) * y_inc + y_orig
        times = (np.arange(len(samples)) - x_ref) * x_inc + x_orig

        return {
            "channel": channel,
            "n_points": len(samples),
            "time_s": times.tolist(),
            "voltage_v": voltages.tolist(),
            "x_increment_s": x_inc,
            "y_increment_v": y_inc,
            "stats": {
                "v_min": float(voltages.min()),
                "v_max": float(voltages.max()),
                "v_mean": float(voltages.mean()),
                "v_rms": float(np.sqrt(np.mean(voltages**2))),
                "t_start_s": float(times[0]),
                "t_end_s": float(times[-1]),
            },
        }

    # ---------------------------------------------------------- serial decode

    def setup_uart(
        self,
        bus: int = 1,
        rx_channel: int = 1,
        baud: int = 115200,
        data_bits: int = 8,
        parity: str = "NONE",
        stop_bits: float = 1,
        polarity: str = "NORMAL",
        tx_channel: int | None = None,
    ) -> None:
        """
        Configure a bus for UART decode.
        polarity: NORMAL (idle high, RS-232) or INVERTED (idle low, TTL/CMOS common).
        """
        b = f"SBUS{bus}"
        self.write(f":{b}:MODE UART")
        self.write(f":{b}:UART:SOURce:RX CHANnel{rx_channel}")
        if tx_channel is not None:
            self.write(f":{b}:UART:SOURce:TX CHANnel{tx_channel}")
        self.write(f":{b}:UART:BAUDrate {baud}")
        self.write(f":{b}:UART:PARity {parity.upper()}")
        self.write(f":{b}:UART:BITorder LSBFirst")
        self.write(f":{b}:DISPlay ON")

    def setup_uart_trigger(
        self,
        bus: int = 1,
        trigger_on: str = "RXSTART",
        data_value: int | None = None,
    ) -> None:
        """
        Trigger on a UART event.
        trigger_on: RXSTART | TXSTART | RXDATA | TXDATA | RXPARITY | TXPARITY
        data_value: byte value to match when trigger_on is RXDATA or TXDATA.
        """
        self.write(f":TRIGger:MODE SBUS{bus}")
        t = trigger_on.upper()
        self.write(f":TRIGger:SBUS{bus}:UART:TYPE {t}")
        if data_value is not None and t in ("RXDATA", "TXDATA"):
            self.write(f":TRIGger:SBUS{bus}:UART:DATA #h{data_value:02X}")

    def get_serial_data(self, bus: int = 1) -> dict:
        """
        Trigger a single capture, wait for the scope to stop,
        then read decoded frames from the lister.
        """
        import time
        self.write("*CLS")
        self.write(":LISTer:DISPlay ON")
        self.write(":SINGle")
        # Poll until RUN bit (bit 3) clears — scope has stopped
        for _ in range(100):
            cond = int(self.query(":OPERegister:CONDition?"))
            if not (cond & 8):
                break
            time.sleep(0.1)
        self.inst.write(":LISTer:DATA?")
        raw_bytes = self._read_ieee_block()
        text = raw_bytes.decode("utf-8", errors="ignore")
        rows = [r.strip() for r in text.splitlines() if r.strip()]
        return {"bus": bus, "rows": rows, "n_frames": max(0, len(rows) - 1)}

    def get_bus_state(self, bus: int = 1) -> dict:
        """Return current bus configuration."""
        b = f"SBUS{bus}"
        return {
            "bus": bus,
            "mode": self.query(f":{b}:MODE?"),
            "display": self.query(f":{b}:DISPlay?"),
            "baud": self.query(f":{b}:UART:BAUDrate?"),
            "rx_source": self.query(f":{b}:UART:SOURce:RX?"),
            "tx_source": self.query(f":{b}:UART:SOURce:TX?"),
            "parity": self.query(f":{b}:UART:PARity?"),
            "bit_order": self.query(f":{b}:UART:BITorder?"),
        }

    # ---------------------------------------------------------- screenshot

    def screenshot(self) -> bytes:
        """Return raw PNG bytes of the current scope display."""
        self.inst.write(":DISPlay:DATA? PNG")
        return self._read_ieee_block()

    def _read_ieee_block(self) -> bytes:
        """
        Read an IEEE 488.2 definite-length binary block response using
        PyVISA's native reader, which handles the header and termination
        character correctly without leaving ghost bytes in the buffer.
        """
        return bytes(self.inst.read_binary_values(datatype="B", container=bytes))

    # ---------------------------------------------------------- state

    def get_state(self) -> dict:
        """Return a full snapshot of the scope's current configuration."""
        return {
            "idn": self.idn(),
            "timebase": self.get_timebase(),
            "trigger": self.get_trigger(),
            "channels": {ch: self.get_channel(ch) for ch in range(1, 5)},
        }

    def close(self) -> None:
        self.inst.close()

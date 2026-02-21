"""
Keysight MSOX2024A oscilloscope connection via PyVISA over Ethernet.
Usage: .venv/bin/python connect.py
"""
import pyvisa

SCOPE_IP = "10.42.0.190"
RESOURCE_STRING = f"TCPIP0::{SCOPE_IP}::inst0::INSTR"


def connect():
    rm = pyvisa.ResourceManager("@py")
    scope = rm.open_resource(RESOURCE_STRING)
    scope.timeout = 5000  # ms
    idn = scope.query("*IDN?")
    print(f"Connected: {idn.strip()}")
    return scope


if __name__ == "__main__":
    scope = connect()
    scope.close()

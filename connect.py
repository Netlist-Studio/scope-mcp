"""
Keysight MSOX2024A oscilloscope connection via PyVISA over Ethernet.
Usage: .venv/bin/python connect.py --host 192.168.1.100
       SCOPE_IP=192.168.1.100 .venv/bin/python connect.py
"""
import argparse
import os
import sys

import pyvisa


def connect(ip: str):
    resource = f"TCPIP0::{ip}::inst0::INSTR"
    rm = pyvisa.ResourceManager("@py")
    scope = rm.open_resource(resource)
    scope.timeout = 5000  # ms
    idn = scope.query("*IDN?")
    print(f"Connected: {idn.strip()}")
    return scope


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Test connection to Keysight MSOX2024A")
    parser.add_argument(
        "--host",
        default=os.environ.get("SCOPE_IP", ""),
        help="Oscilloscope IP address (or set SCOPE_IP env var)",
    )
    args = parser.parse_args()

    if not args.host:
        print("Error: oscilloscope IP address required. Use --host <ip> or set SCOPE_IP.", file=sys.stderr)
        sys.exit(1)

    scope = connect(args.host)
    scope.close()

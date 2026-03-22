from __future__ import annotations

import os
import subprocess
import sys
import warnings

import pandas as pd

# Allow users to override the ADOMD DLL path via environment variable.
# Default assumes the "adom client" folder sits next to the package root.
_ADOMD_PATH = os.environ.get(
    "ADOMD_PATH",
    os.path.join(os.path.dirname(__file__), "adom_client"),
)
sys.path.append(os.path.abspath(_ADOMD_PATH))

import clr  # noqa: E402 — must follow sys.path mutation

clr.AddReference("Microsoft.AnalysisServices.AdomdClient")
from pyadomd import Pyadomd  # noqa: E402


def get_pbi_port() -> str:
    """Return the TCP port that the local Power BI msmdsrv.exe is listening on."""
    tasklist = subprocess.check_output(
        'tasklist /fi "imagename eq msmdsrv.exe"', shell=True
    ).decode()
    pids = [line.split()[1] for line in tasklist.splitlines() if "msmdsrv" in line]
    if not pids:
        raise RuntimeError(
            "msmdsrv.exe is not running. Open a Power BI Desktop file and try again."
        )
    pid = pids[0]

    netstat = subprocess.check_output("netstat -ano", shell=True).decode()
    ports = [
        line.split()[1].split(":")[-1]
        for line in netstat.splitlines()
        if "LISTENING" in line and line.strip().endswith(pid)
    ]
    if not ports:
        raise RuntimeError(
            f"Could not find a listening port for msmdsrv.exe (PID {pid})."
        )
    return ports[0]


def get_open_models(port: str) -> str:
    """Return the catalog name of the open Power BI model on *port*.

    Raises RuntimeError if no model is open.
    Warns if more than one model is found (the first is used).
    """
    conn_str = f"Provider=MSOLAP;Data Source=localhost:{port};"
    with Pyadomd(conn_str) as conn:
        with conn.cursor().execute("SELECT * FROM $SYSTEM.DBSCHEMA_CATALOGS") as cur:
            catalogs = [row[0] for row in cur.fetchall()]

    if not catalogs:
        raise RuntimeError(f"No Power BI models are open on port {port}.")
    if len(catalogs) > 1:
        warnings.warn(
            f"Multiple models found: {catalogs}. Using '{catalogs[0]}'.",
            stacklevel=2,
        )
    return catalogs[0]


def get_connected_file() -> str:
    """Return the .pbix filename of the open Power BI Desktop report.

    Walks up from msmdsrv.exe to its parent PBIDesktop.exe process and
    extracts the file path from the command line.  Falls back to the
    catalog GUID if the path cannot be determined.
    """
    import re

    # Step 1: get msmdsrv.exe PID (same logic as get_pbi_port)
    tasklist = subprocess.check_output(
        'tasklist /fi "imagename eq msmdsrv.exe"', shell=True
    ).decode()
    pids = [line.split()[1] for line in tasklist.splitlines() if "msmdsrv" in line]
    if not pids:
        return "unknown.pbix"
    msmd_pid = pids[0]

    # Step 2: find the parent PID (PBIDesktop.exe)
    parent_out = subprocess.check_output(
        f"wmic process where ProcessId={msmd_pid} get ParentProcessId",
        shell=True,
    ).decode()
    parent_ids = [l.strip() for l in parent_out.splitlines() if l.strip().isdigit()]
    if not parent_ids:
        port = get_pbi_port()
        return f"{get_open_models(port)}.pbix"
    parent_pid = parent_ids[0]

    # Step 3: get the command line of PBIDesktop.exe to find the .pbix path
    cmd_out = subprocess.check_output(
        f"wmic process where ProcessId={parent_pid} get CommandLine",
        shell=True,
    ).decode()
    match = re.search(r'"([^"]+\.pbix)"', cmd_out, re.IGNORECASE)
    if match:
        return os.path.basename(match.group(1))

    # Fallback: use catalog name
    port = get_pbi_port()
    return f"{get_open_models(port)}.pbix"


def list_tables() -> list[str]:
    """Return names of all tables (including calculated tables) in the open Power BI model."""
    df = run_dax_query("EVALUATE INFO.TABLES()")
    return df["[Name]"].tolist()


def run_dax_query(dax_query: str) -> pd.DataFrame:
    """Execute *dax_query* against the currently open Power BI model."""
    port = get_pbi_port()
    catalog = get_open_models(port)
    conn_str = (
        f"Provider=MSOLAP;Data Source=localhost:{port};Initial Catalog={catalog};"
    )
    with Pyadomd(conn_str) as conn:
        with conn.cursor().execute(dax_query) as cur:
            return pd.DataFrame(
                cur.fetchall(), columns=[col[0] for col in cur.description]
            )

"""Exec Uvicorn as PID 1, using the port assigned by the PaaS."""
import os

port = str(int(os.environ.get("PORT", "8000")))
os.execvp("uvicorn", ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", port])

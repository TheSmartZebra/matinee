"""Matinee: makes a family version of your own movie files."""
import os

# Before any library is loaded, here and in every program this one starts: no usage data to anyone, no looking for models online.
# The version of onnxruntime for Linux otherwise reports to Microsoft as soon as it is imported.
os.environ.update(ORT_DISABLE_TELEMETRY="1", DO_NOT_TRACK="1", HF_HUB_DISABLE_TELEMETRY="1", HF_HUB_OFFLINE="1")

VERSION = "1.0.1"

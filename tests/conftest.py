"""Tests always run on generated sample data, even when a GRID store exists on this machine."""
import os

os.environ["RIFT_DATA"] = "sample"

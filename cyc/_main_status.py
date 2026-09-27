"""Compatibility shim for the former private CLI status module."""

from cyc.main_status import show_lljit_status

__all__: list[str] = ["show_lljit_status"]

"""Shared contract enumerations."""

from enum import StrEnum


class AccessClass(StrEnum):
    PUBLIC = "PUBLIC"
    TRUTH = "TRUTH"
    TX = "TX"
    RECEIVER = "RECEIVER"
    LABEL = "LABEL"
    OUTPUT = "OUTPUT"

"""Receiver-derived evidence columns shared by method implementations."""


def evidence_columns(table):
    return tuple(name for name in table.column_names if name.startswith("ev_"))

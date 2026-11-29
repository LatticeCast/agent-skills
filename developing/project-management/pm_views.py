#!/usr/bin/env python3
"""Seed a PM table and manage views, the way the web client does.

LatticeCast has no view or template routes. A template is a table created with
its columns; a view is a row of the workspace's `_config` table:

    type 'view'         data {table_id, name, type, config}   row_id is the view_id
    type 'view_orders'  data {table_id, order, default_view, view_config}

Reads LC_API and LC_AUTH_HEADER like lc_api.sh, which wraps every command here.
"""

from __future__ import annotations

import json
import os
import sys
import urllib.parse
import urllib.request


def call(method: str, path: str, body: object = None) -> object:
    name, value = os.environ["LC_AUTH_HEADER"].split(":", 1)
    request = urllib.request.Request(
        os.environ["LC_API"] + path,
        method=method,
        data=None if body is None else json.dumps(body).encode(),
        headers={name: value.strip(), "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        text = response.read()
    return json.loads(text) if text else None


def choices(name: str, values: str) -> dict:
    return {"name": name, "type": "text",
            "options": {"display": "select", "choices": [{"value": v} for v in values.split()]}}


PM_COLUMNS = [
    {"name": "Title", "type": "text"},
    {"name": "Doc", "type": "blob", "options": {"kind": "text"}},
    choices("Type", "epic story task bug"),
    choices("Status", "todo in_progress testing debugging review done merged"),
    choices("Priority", "critical high medium low"),
    {"name": "Assignee", "type": "text"},
    {"name": "Start Date", "type": "int", "options": {"display": "date"}},
    {"name": "Due Date", "type": "int", "options": {"display": "date"}},
    {"name": "Estimate", "type": "int"},
    {"name": "Tags", "type": "strings"},
    {"name": "Description", "type": "text"},
    {"name": "Parent", "type": "text"},
]


class Config:
    """The `_config` table of the workspace that holds `table_id`."""

    def __init__(self, table_id: int) -> None:
        self.table_id = table_id
        workspace = call("GET", f"/tables/{table_id}")["workspace_id"]
        found = [t for t in call("GET", "/tables")
                 if t["workspace_id"] == workspace and t["table_name"] == "_config"]
        table = found[0] if found else call("POST", "/tables", {
            "table_name": "_config", "workspace_id": workspace,
            "columns": [{"name": "type", "type": "text"}, {"name": "data", "type": "text"}]})
        self.rows = f"/tables/{table['table_id']}/rows"
        self.id = table["table_id"]
        self.col = {c["name"]: c["column_id"] for c in table["columns"]}

    def entries(self) -> list[tuple[int, str, dict]]:
        query = urllib.parse.urlencode({"table_ids": json.dumps([self.id]), "desc": "false"})
        found = []
        for row in call("GET", f"/rows?{query}")["items"]:
            data = json.loads(row["row_data"][self.col["data"]])
            if data["table_id"] == self.table_id:
                found.append((row["row_id"], row["row_data"][self.col["type"]], data))
        return found

    def write(self, row_id: int | None, kind: str, data: dict) -> int:
        row = {"row_data": {self.col["type"]: kind,
                            self.col["data"]: json.dumps({**data, "table_id": self.table_id})}}
        if row_id is None:
            return call("POST", self.rows, row)["row_id"]
        return call("PATCH", f"{self.rows}/{row_id}", row)["row_id"]

    def views(self) -> list[dict]:
        return [{"view_id": row_id, **{k: v for k, v in data.items() if k != "table_id"}}
                for row_id, kind, data in self.entries() if kind == "view"]


def create_table(name: str, workspace_id: str, kind: str = "pm") -> dict:
    if kind != "pm":
        sys.exit(f"unknown template {kind!r}: this skill seeds only 'pm'")
    table = call("POST", "/tables", {"table_name": name, "workspace_id": workspace_id, "columns": PM_COLUMNS})
    col = {c["name"]: c["column_id"] for c in table["columns"]}
    config = Config(table["table_id"])
    board = config.write(None, "view", {"name": "Sprint Board", "type": "kanban", "config": {
        "group_by": col["Status"], "card_fields": [col["Title"], col["Priority"], col["Assignee"]]}})
    roadmap = config.write(None, "view", {"name": "Roadmap", "type": "timeline", "config": {
        "start_col": col["Start Date"], "end_col": col["Due Date"],
        "color_by": col["Status"], "group_by": col["Type"]}})
    config.write(None, "view_orders", {"order": [board, roadmap], "default_view": board, "view_config": {}})
    return table


def main(command: str, *args: str) -> object:
    if command == "create-table":
        return create_table(*args)
    config = Config(int(args[0]))
    if command == "view-list":
        return config.views()
    if command == "view-create":
        view = {"config": {}, **json.loads(args[1])}
        return {"view_id": config.write(None, "view", view), **view}
    view_id = int(args[1])
    view = next((v for v in config.views() if v["view_id"] == view_id), None)
    if view is None:
        sys.exit(f"view {view_id} not found")
    if command == "view-get":
        return view
    if command == "view-update":
        view = {**view, **json.loads(args[2])}
        del view["view_id"]
        config.write(view_id, "view", view)
        return {"view_id": view_id, **view}
    if command == "view-delete":
        return call("DELETE", f"{config.rows}/{view_id}")
    sys.exit(f"unknown command {command!r}")


if __name__ == "__main__":
    print(json.dumps(main(*sys.argv[1:])))

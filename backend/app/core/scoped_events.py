"""Normalize change evidence for both the scoped dashboard and its table timeline."""
from datetime import UTC, timedelta, timezone
import json

IMPORT_EVENT = "DICTIONARY_DATASET_CREATE"
BEIJING = timezone(timedelta(hours=8))
REGISTER = {"CREATE", "元数据登记"}
REVISIONS = {"DESCRIPTION": "描述修订", "CALIBER": "口径修订", "MODIFY_COLUMN": "字段变更"}


def local_time(stamp):
    """The application persists UTC without a time zone."""
    return stamp.replace(tzinfo=UTC).astimezone(BEIJING)


def classify(kind, asset_id, snapshot):
    """Read dictionary history internally. Never project its snapshots, actors or text."""
    if kind in REGISTER:
        return "新增登记"
    if kind in REVISIONS:
        return REVISIONS[kind]
    if kind not in ("DICT_CHANGE", "DICT_REVERSE"):
        return None
    try:
        event = json.loads(snapshot)
        before, after = event["before"], event["after"]
        if after["datasetId"] != asset_id:
            return None
        if before is None and kind == "DICT_CHANGE":
            return "新增登记"
        if before["datasetId"] != asset_id:
            return None
        return "反向修订" if kind == "DICT_REVERSE" else "字典修订"
    except (ValueError, TypeError, KeyError, RecursionError):
        return None

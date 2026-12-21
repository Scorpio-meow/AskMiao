from typing import Any, Dict, FrozenSet, List
from sqlalchemy import inspect
from app.core.tool_secrets import decrypt_for_display
UNAUDITED_COLUMNS = frozenset({"updated_at"})
def column_values(row: Any, secret_columns: FrozenSet[str]) -> Dict[str, Any]:
    return {
        attr.key: decrypt_for_display(getattr(row, attr.key))[0] if attr.key in secret_columns else getattr(row, attr.key)
        for attr in inspect(row).mapper.column_attrs
    }
def changed_columns(before: Dict[str, Any], row: Any, secret_columns: FrozenSet[str]) -> List[str]:
    after = column_values(row, secret_columns)
    return sorted(key for key, value in after.items() if key not in UNAUDITED_COLUMNS and before[key] != value)
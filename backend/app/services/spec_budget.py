from typing import Any, List, Type
JSON_NODE_CHARS = 4
def json_chars(value: Any, limit: int) -> int:
    total = 0
    stack: List[Any] = [value]
    while stack and total <= limit:
        current = stack.pop()
        total += JSON_NODE_CHARS
        if isinstance(current, str):
            total += len(current)
        elif isinstance(current, dict):
            total += sum(len(key) if isinstance(key, str) else JSON_NODE_CHARS for key in current)
            stack.extend(current.values())
        elif isinstance(current, (list, tuple)):
            stack.extend(current)
    return total
class Budget:
    def __init__(self, limit: int, error: Type[Exception], message: str):
        self.left = limit
        self._error = error
        self._message = message
    def spend(self, amount: int) -> None:
        self.left -= amount
        if self.left < 0:
            raise self._error(self._message)
    def spend_value(self, value: Any) -> None:
        self.spend(json_chars(value, max(self.left, 0)))
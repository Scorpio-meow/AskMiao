import re
from typing import Any, Callable, List
import yaml
INT_TAG = "tag:yaml.org,2002:int"
FLOAT_TAG = "tag:yaml.org,2002:float"
REPLACED_TAGS = frozenset({INT_TAG, FLOAT_TAG, "tag:yaml.org,2002:merge", "tag:yaml.org,2002:value"})
CORE_INT = re.compile(r"^(?:[-+]?0b[0-1_]+|[-+]?0[0-7_]+|[-+]?(?:0|[1-9][0-9_]*)|[-+]?0x[0-9a-fA-F_]+)$")
CORE_FLOAT = re.compile(r"^(?:[-+]?[0-9][0-9_]*\.[0-9_]*(?:[eE][-+][0-9]+)?|\.[0-9][0-9_]*(?:[eE][-+][0-9]+)?|[-+]?\.(?:inf|Inf|INF)|\.(?:nan|NaN|NAN))$")
class YamlAliasError(yaml.YAMLError):
    pass
class StrictYamlLoader(yaml.SafeLoader):
    allow_aliases = False
    yaml_implicit_resolvers = {
        first: [(tag, pattern) for tag, pattern in resolvers if tag not in REPLACED_TAGS]
        for first, resolvers in yaml.SafeLoader.yaml_implicit_resolvers.items()
    }
    def compose_node(self, parent: Any, index: Any) -> Any:
        if not self.allow_aliases and self.check_event(yaml.AliasEvent):
            raise YamlAliasError("不可使用 YAML 別名（*alias）")
        return super().compose_node(parent, index)
    def process_directives(self) -> Any:
        version, declared_handles = super().process_directives()
        if declared_handles:
            raise yaml.YAMLError("不可使用 YAML %TAG 宣告")
        return version, declared_handles
    def flatten_mapping(self, node: Any) -> None:
        return
    def construct_number(self, node: Any) -> Any:
        if ":" in self.construct_scalar(node):
            raise yaml.YAMLError("不支援 60 進位數字")
        return self.construct_yaml_int(node) if node.tag == INT_TAG else self.construct_yaml_float(node)
class AliasYamlLoader(StrictYamlLoader):
    allow_aliases = True
StrictYamlLoader.add_implicit_resolver(INT_TAG, CORE_INT, list("-+0123456789"))
StrictYamlLoader.add_implicit_resolver(FLOAT_TAG, CORE_FLOAT, list("-+0123456789."))
StrictYamlLoader.add_constructor(INT_TAG, StrictYamlLoader.construct_number)
StrictYamlLoader.add_constructor(FLOAT_TAG, StrictYamlLoader.construct_number)
def _parsed(read: Callable[[Any], Any], allow_aliases: bool) -> Any:
    try:
        return read(AliasYamlLoader if allow_aliases else StrictYamlLoader)
    except (ValueError, LookupError, AttributeError, TypeError, OverflowError, RecursionError) as e:
        raise yaml.YAMLError(f"YAML 內容無法解析（{type(e).__name__}）") from e
def load(text: str, allow_aliases: bool = False) -> Any:
    return _parsed(lambda loader: yaml.load(text, Loader=loader), allow_aliases)
def load_all(text: str, allow_aliases: bool = False) -> List[Any]:
    return _parsed(lambda loader: list(yaml.load_all(text, Loader=loader)), allow_aliases)
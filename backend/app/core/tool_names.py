WEB_TOOL_NAMES = ("web_search", "web_fetch")
SKILL_TOOL_NAMES = ("activate_skill", "read_skill_resource")
SKILL_SCRIPT_TOOL_NAME = "run_skill_script"
KNOWLEDGE_TOOL_NAMES = ("search_knowledge_base", "filter_and_count_records")
BUILTIN_TOOL_NAMES = KNOWLEDGE_TOOL_NAMES + WEB_TOOL_NAMES + SKILL_TOOL_NAMES
LIST_FILES_TOOL_NAME = "list_conversation_files"
READ_FILE_TOOL_NAME = "read_conversation_file"
CREATE_FILE_TOOL_NAME = "create_conversation_file"
EDIT_FILE_TOOL_NAME = "edit_conversation_file"
DELETE_FILE_TOOL_NAME = "delete_conversation_file"
FILE_TOOL_NAMES = (
    LIST_FILES_TOOL_NAME,
    READ_FILE_TOOL_NAME,
    CREATE_FILE_TOOL_NAME,
    EDIT_FILE_TOOL_NAME,
    DELETE_FILE_TOOL_NAME,
)
UPDATE_PLAN_TOOL_NAME = "update_plan"
ASK_USER_TOOL_NAME = "ask_user"
DELEGATE_TOOL_NAME = "delegate_research"
MCP_CATALOG_TOOL_NAMES = ("read_mcp_resource", "get_mcp_prompt")
MCP_TOOL_PREFIX = "mcp_"
MCP_SEARCH_TOOL_NAME = "search_mcp_tools"
MCP_CALL_TOOL_NAME = "call_mcp_tool"
IMAGE_ZOOM_TOOL_NAME = "zoom_image"
RESERVED_TOOL_NAMES = frozenset((
    *BUILTIN_TOOL_NAMES,
    *FILE_TOOL_NAMES,
    *MCP_CATALOG_TOOL_NAMES,
    MCP_SEARCH_TOOL_NAME,
    MCP_CALL_TOOL_NAME,
    IMAGE_ZOOM_TOOL_NAME,
    SKILL_SCRIPT_TOOL_NAME,
    UPDATE_PLAN_TOOL_NAME,
    ASK_USER_TOOL_NAME,
    DELEGATE_TOOL_NAME,
))
def is_reserved_tool_name(name: str) -> bool:
    return name in RESERVED_TOOL_NAMES or name.startswith(MCP_TOOL_PREFIX)
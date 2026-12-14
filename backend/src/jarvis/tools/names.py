"""Full tool names as the Agent SDK reports them (D-033: same names as Claude Code).

Only the names that other modules refer to by name live here. The rest of the catalog
is written with the connector prefixes in ``catalog.py``.
"""

GMAIL_PREFIX = "mcp__claude_ai_Gmail__"
CALENDAR_PREFIX = "mcp__claude_ai_Google_Calendar__"
NOTION_PREFIX = "mcp__claude_ai_Notion__"

GMAIL_SEARCH_THREADS = f"{GMAIL_PREFIX}search_threads"
GMAIL_LABEL_MESSAGE = f"{GMAIL_PREFIX}label_message"
GMAIL_UNLABEL_MESSAGE = f"{GMAIL_PREFIX}unlabel_message"
GMAIL_LABEL_THREAD = f"{GMAIL_PREFIX}label_thread"
GMAIL_UNLABEL_THREAD = f"{GMAIL_PREFIX}unlabel_thread"
GMAIL_UPDATE_MESSAGE_LABELS = f"{GMAIL_PREFIX}update_message_labels"

CALENDAR_CREATE_EVENT = f"{CALENDAR_PREFIX}create_event"
CALENDAR_DELETE_EVENT = f"{CALENDAR_PREFIX}delete_event"

NOTION_FETCH = f"{NOTION_PREFIX}notion-fetch"
NOTION_QUERY_DATA_SOURCES = f"{NOTION_PREFIX}notion-query-data-sources"
NOTION_CREATE_PAGES = f"{NOTION_PREFIX}notion-create-pages"
NOTION_CREATE_DATABASE = f"{NOTION_PREFIX}notion-create-database"
NOTION_DELETE_PAGES = f"{NOTION_PREFIX}notion-delete-pages"
NOTION_DELETE_DATABASES = f"{NOTION_PREFIX}notion-delete-databases"
NOTION_RESTORE_PAGES = f"{NOTION_PREFIX}notion-restore-pages"

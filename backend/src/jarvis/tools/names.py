"""Full tool names as the Agent SDK reports them (D-033: same names as Claude Code).

Only the names that other modules refer to by name live here. The rest of the catalog
is written with the connector prefixes in ``catalog.py``.
"""

GMAIL_PREFIX = "mcp__claude_ai_Gmail__"
CALENDAR_PREFIX = "mcp__claude_ai_Google_Calendar__"
NOTION_PREFIX = "mcp__claude_ai_Notion__"

GMAIL_SEARCH_THREADS = f"{GMAIL_PREFIX}search_threads"
GMAIL_GET_MESSAGE = f"{GMAIL_PREFIX}get_message"
GMAIL_LIST_LABELS = f"{GMAIL_PREFIX}list_labels"
GMAIL_TRASH_MESSAGE = f"{GMAIL_PREFIX}trash_message"
GMAIL_UNTRASH_MESSAGE = f"{GMAIL_PREFIX}untrash_message"
GMAIL_LABEL_MESSAGE = f"{GMAIL_PREFIX}label_message"
GMAIL_UNLABEL_MESSAGE = f"{GMAIL_PREFIX}unlabel_message"
GMAIL_LABEL_THREAD = f"{GMAIL_PREFIX}label_thread"
GMAIL_UNLABEL_THREAD = f"{GMAIL_PREFIX}unlabel_thread"
GMAIL_UPDATE_MESSAGE_LABELS = f"{GMAIL_PREFIX}update_message_labels"

CALENDAR_LIST_CALENDARS = f"{CALENDAR_PREFIX}list_calendars"
CALENDAR_LIST_EVENTS = f"{CALENDAR_PREFIX}list_events"
CALENDAR_CREATE_EVENT = f"{CALENDAR_PREFIX}create_event"
CALENDAR_DELETE_EVENT = f"{CALENDAR_PREFIX}delete_event"
CALENDAR_UPDATE_EVENT = f"{CALENDAR_PREFIX}update_event"
CALENDAR_GET_EVENT = f"{CALENDAR_PREFIX}get_event"

NOTION_FETCH = f"{NOTION_PREFIX}notion-fetch"
NOTION_QUERY_DATA_SOURCES = f"{NOTION_PREFIX}notion-query-data-sources"
NOTION_CREATE_PAGES = f"{NOTION_PREFIX}notion-create-pages"
NOTION_CREATE_DATABASE = f"{NOTION_PREFIX}notion-create-database"
NOTION_CREATE_VIEW = f"{NOTION_PREFIX}notion-create-view"
NOTION_DELETE_PAGES = f"{NOTION_PREFIX}notion-delete-pages"
NOTION_DELETE_DATABASES = f"{NOTION_PREFIX}notion-delete-databases"
NOTION_RESTORE_PAGES = f"{NOTION_PREFIX}notion-restore-pages"

# Jarvis local tools (D-056): an in-process MCP server named "jarvis" in the SDK.
LOCAL_SERVER_NAME = "jarvis"
LOCAL_PREFIX = f"mcp__{LOCAL_SERVER_NAME}__"

TODOS_LIST = f"{LOCAL_PREFIX}todos_list"
TODO_SET_STATUS = f"{LOCAL_PREFIX}todo_set_status"
TODOS_REFRESH = f"{LOCAL_PREFIX}todos_refresh"

# Integrated tool that loads deferred tools (D-061). In exact: only ``select:`` of listed calls.
TOOL_SEARCH = "ToolSearch"
# The integrated web search (D-042, D-069). It runs only in the news batch.
WEB_SEARCH = "WebSearch"
PROJECT_CREATE = f"{LOCAL_PREFIX}project_create"
PROJECT_FINISH = f"{LOCAL_PREFIX}project_finish"
# Proposes an event with guests (D-052): it registers a proposal and creates nothing (plan § 5).
EVENT_PROPOSE = f"{LOCAL_PREFIX}event_propose"

# News (plan phase 3, § 6 step 5): read the cache, and schedule the Refresh of the topics.
NEWS_READ = f"{LOCAL_PREFIX}news_read"
NEWS_REFRESH = f"{LOCAL_PREFIX}news_refresh"

# Mail triage (plan phase 4, § 5): the classes the model gives (only in the mail context, D-080),
# the read of the last pass, and the schedule of a triage pass.
MAIL_CLASSES = f"{LOCAL_PREFIX}mail_classes"
MAIL_READ = f"{LOCAL_PREFIX}mail_read"
MAIL_TRIAGE = f"{LOCAL_PREFIX}mail_triage"
# An order asks for a rule: it becomes a proposal the user accepts in Actions (D-084, D-087). Only
# the chat context admits it; an email never reaches it.
MAIL_RULE_PROPOSE = f"{LOCAL_PREFIX}mail_rule_propose"

# The daily summary (phase 5, D-095, D-097): schedules the summary after the order in progress.
SUMMARY_RUN = f"{LOCAL_PREFIX}summary_run"

LOCAL_TOOL_NAMES: tuple[str, ...] = (
    TODOS_LIST,
    TODO_SET_STATUS,
    TODOS_REFRESH,
    PROJECT_CREATE,
    PROJECT_FINISH,
    EVENT_PROPOSE,
    NEWS_READ,
    NEWS_REFRESH,
    MAIL_CLASSES,
    MAIL_READ,
    MAIL_TRIAGE,
    MAIL_RULE_PROPOSE,
    SUMMARY_RUN,
)

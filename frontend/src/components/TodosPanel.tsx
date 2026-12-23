import { useEffect, useState } from "react";
import { ApiError, describeError, WRITES_BLOCKED_CODE } from "../api/client";
import { useApi, useDashboard } from "../state/contexts";
import { REFRESH_FAILED } from "../refresh/usePanelRefresh";
import { changesText, formatUpdatedAt, type TodoItem, type TodoStatus } from "../todos/model";
import { Button } from "../ui/Button";
import { CARD, GROUP_HEADING } from "../ui/classes";
import { RefreshIcon } from "../ui/icons";
import { Panel } from "./Panel";

/**
 * The TO-DOs panel (plan § 9). It reads the cache when it opens (GET /todos) and then follows the
 * `panel` events. A check or Start changes the screen at once and asks the backend to queue it;
 * a refused request reads the cache again. Refresh is the only way to ask Notion (D-057).
 */
export function TodosPanel({ className = "" }: { className?: string }) {
  const api = useApi();
  const { state, dispatch } = useDashboard();
  const [sending, setSending] = useState(false);
  // The reads counter when Sync was sent: Sync waits until a read (the result) arrives.
  const [syncFrom, setSyncFrom] = useState<number | null>(null);
  const syncing = syncFrom !== null && state.todosReads === syncFrom;
  const [error, setError] = useState<string | null>(null);
  // The command of the last Refresh: when its job fails, the panel says so (no `panel` comes).
  const [refreshId, setRefreshId] = useState<string | null>(null);
  const refreshFailed = refreshId !== null && refreshId in state.commandErrors;
  const todos = state.todos;
  const blocked = state.todosBlocked;
  const busy = sending || state.status.state !== "idle";

  useEffect(() => {
    let active = true;
    api
      .getTodos()
      .then((data) => {
        if (active) {
          dispatch({ type: "todos-loaded", data });
        }
      })
      .catch((failure: unknown) => {
        if (active) {
          setError(describeError(failure));
        }
      });
    return () => {
      active = false;
    };
  }, [api, dispatch]);

  function refresh(): void {
    setSending(true);
    setError(null);
    setRefreshId(null);
    api
      .refreshTodos()
      .then((accepted) => {
        setRefreshId(accepted.command_id);
      })
      .catch((failure: unknown) => {
        setError(describeError(failure));
      })
      .finally(() => {
        setSending(false);
      });
  }

  function sync(): void {
    setSyncFrom(state.todosReads);
    setError(null);
    api.syncTodos().catch((failure: unknown) => {
      // Only a refused request ends the wait early; an accepted one waits for its result.
      setSyncFrom(null);
      setError(describeError(failure));
    });
  }

  function changeStatus(todoId: string, status: TodoStatus): void {
    setError(null);
    dispatch({ type: "todo-status", todoId, status });
    api
      .setTodoStatus(todoId, status)
      .catch((failure: unknown) => {
        if (failure instanceof ApiError && failure.code === WRITES_BLOCKED_CODE) {
          dispatch({ type: "todos-blocked", reason: failure.message });
        } else {
          setError(describeError(failure));
        }
        // The screen showed the change at once: the cache says what is true.
        return api.getTodos().then((data) => {
          dispatch({ type: "todos-loaded", data });
        });
      })
      .catch(() => undefined);
  }

  const pending = todos?.pending_sync ?? 0;
  const showEmpty = todos === null || todos.updated_at === null;
  const message = blocked ?? error ?? (refreshFailed ? REFRESH_FAILED : null);
  const knownOriginal = (todo: TodoItem): TodoStatus | undefined =>
    todo.original_status ?? state.todoOriginals[todo.id];
  const updated = formatUpdatedAt(todos?.updated_at ?? null);

  return (
    <Panel
      id="todos-title"
      title="TO-DOs"
      className={className}
      meta={updated !== null ? `Updated ${updated}` : "Not read yet"}
      actions={
        <>
          <Button icon={<RefreshIcon spinning={sending} />} onClick={refresh} disabled={busy}>
            Refresh
          </Button>
          <Button
            onClick={sync}
            // Like Refresh: not while the queue is busy, nor until the result arrives.
            disabled={pending === 0 || syncing || state.status.state !== "idle" || blocked !== null}
          >
            Sync
          </Button>
        </>
      }
    >
      {todos?.sources_configured === false && (
        <p className="text-sm text-amber-200">Notion sources are not configured for this profile</p>
      )}
      {todos?.stale === true && todos.updated_at !== null && (
        <p className="text-sm text-amber-200">The last Refresh failed; showing the last good read.</p>
      )}
      {todos?.stale === true && todos.updated_at === null && (
        <p className="text-sm text-amber-200">The last Refresh failed.</p>
      )}
      {message !== null && (
        <p role="alert" className="text-sm text-rose-300">
          {message}
        </p>
      )}
      {/* With no changes the text is for screen readers only: the line does not take room. */}
      <p aria-live="polite" className={pending === 0 ? "sr-only" : "text-xs text-slate-300"}>
        {changesText(pending)}
      </p>
      {showEmpty && (
        <div>
          <p className="text-sm text-slate-400">No TO-DOs loaded yet</p>
          {todos?.sources_configured !== false && (
            <p className="text-sm text-slate-500">Press Refresh to read them from Notion.</p>
          )}
        </div>
      )}
      <div className="jv-list flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto pr-1">
        {!showEmpty && (
          <>
            <TodoList
              title="Today"
              empty="Nothing for today"
              items={todos?.today ?? []}
              blocked={blocked !== null}
              onChange={changeStatus}
              knownOriginal={knownOriginal}
            />
            <TodoList
              title="Tomorrow"
              empty="Nothing for tomorrow"
              items={todos?.tomorrow ?? []}
              blocked={blocked !== null}
              onChange={changeStatus}
              knownOriginal={knownOriginal}
            />
          </>
        )}
      </div>
    </Panel>
  );
}

interface TodoListProps {
  title: string;
  empty: string;
  items: TodoItem[];
  blocked: boolean;
  onChange: (todoId: string, status: TodoStatus) => void;
  knownOriginal: (todo: TodoItem) => TodoStatus | undefined;
}

function TodoList({ title, empty, items, blocked, onChange, knownOriginal }: TodoListProps) {
  return (
    <section aria-label={title} className="flex flex-col gap-2">
      <h3 className={GROUP_HEADING}>{`${title} (${items.length})`}</h3>
      {items.length === 0 && <p className="text-sm text-slate-500">{empty}</p>}
      <ul className="flex flex-col gap-1.5">
        {items.map((todo) => (
          <TodoRow
            key={todo.id}
            todo={todo}
            blocked={blocked}
            original={knownOriginal(todo)}
            onChange={onChange}
          />
        ))}
      </ul>
    </section>
  );
}

interface TodoRowProps {
  todo: TodoItem;
  blocked: boolean;
  /** The status Notion had before this session's change; unknown after a reload. */
  original: TodoStatus | undefined;
  onChange: (todoId: string, status: TodoStatus) => void;
}

function TodoRow({ todo, blocked, original, onChange }: TodoRowProps) {
  const checked = todo.status === "finished";
  // Unchecking returns the status Notion had. Without it (after a reload) the check waits.
  const checkDisabled = blocked || (checked && original === undefined);
  const inputId = `todo-${todo.id}`;

  return (
    <li className={`flex flex-col gap-1 ${CARD}`}>
      <div className="flex items-start gap-2">
        <input
          id={inputId}
          type="checkbox"
          checked={checked}
          disabled={checkDisabled}
          onChange={() => onChange(todo.id, checked ? (original ?? "pending") : "finished")}
          className="mt-1 size-4 focus-visible:ring-2 focus-visible:ring-accent focus-visible:outline-none"
        />
        <label htmlFor={inputId} className="min-w-0 flex-1 text-slate-100 break-words">
          {todo.name}
        </label>
      </div>
      <div className="flex flex-wrap items-center gap-2 pl-6 text-xs">
        {todo.project !== null && <span className="text-slate-400">{todo.project}</span>}
        {todo.overdue && <span className="rounded bg-rose-500/20 px-1.5 text-rose-200">Overdue</span>}
        {todo.status === "in_progress" && <span className="text-accent">In progress</span>}
        {todo.pending_sync && <span className="text-amber-200">to sync</span>}
        {todo.status === "pending" && !blocked && (
          <Button aria-label={`Start ${todo.name}`} onClick={() => onChange(todo.id, "in_progress")}>
            Start
          </Button>
        )}
      </div>
    </li>
  );
}

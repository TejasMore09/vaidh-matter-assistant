"use client";

import "@xyflow/react/dist/style.css";
import {
  Background,
  Handle,
  MarkerType,
  Position,
  ReactFlow,
  type Edge,
  type Node,
  type OnNodesChange,
  type NodeProps,
} from "@xyflow/react";
import { Ban, CheckCircle2, CircleDashed, Loader2, RotateCcw, XCircle, type LucideIcon } from "lucide-react";
import { useState } from "react";
import { levels, taskName, type Task, type TaskStatus } from "@/lib/run-graph";
import { capital, words } from "@/lib/format";
import { plainText } from "@/lib/titles";
import { cn } from "@/lib/utils";

export const TASK_STATUS: Record<TaskStatus, { word: string; icon: LucideIcon; text: string; border: string }> = {
  waiting: { word: "Waiting", icon: CircleDashed, text: "text-muted-foreground", border: "border-input border-dashed" },
  running: { word: "Running", icon: Loader2, text: "text-info", border: "border-info" },
  done: { word: "Done", icon: CheckCircle2, text: "text-ok", border: "border-ok" },
  failed: { word: "Failed", icon: XCircle, text: "text-bad", border: "border-bad" },
  not_run: { word: "Not run", icon: Ban, text: "text-muted-foreground", border: "border-input border-dashed" },
};

type TaskNode = Node<{ task: Task; selected: boolean; onSelect: (id: string) => void }, "task">;
type LabelNode = Node<{ text: string }, "label">;

function TaskBox({ data }: NodeProps<TaskNode>) {
  const { task, selected, onSelect } = data;
  const status = TASK_STATUS[task.status];
  const Icon = status.icon;
  return (
    <button
      type="button"
      data-testid={`task-${task.id}`}
      data-status={task.status}
      onClick={() => onSelect(task.id)}
      aria-pressed={selected}
      className={cn(
        "nodrag nopan pointer-events-auto block w-60 cursor-pointer rounded-sm border-2 bg-surface px-2.5 py-2 text-left",
        status.border,
        selected && "outline-2 outline-offset-2 outline-ring",
      )}
    >
      <Handle type="target" position={Position.Left} isConnectable={false} />
      <span className={cn("flex items-center gap-1 text-xs font-semibold", status.text)}>
        <Icon
          aria-hidden
          className={cn("size-3.5", task.status === "running" && "animate-spin motion-reduce:animate-none")}
        />
        {status.word}
        {task.replanned && (
          <span className="ml-1 flex items-center gap-0.5 text-warn">
            <RotateCcw aria-hidden className="size-3" /> Replanned
          </span>
        )}
        <span className="ml-auto font-normal text-muted-foreground">{taskName(task.id)}</span>
      </span>
      <span className="mt-1 line-clamp-2 text-[13px] leading-snug">{plainText(task.title)}</span>
      <span className="mt-1 block text-xs text-muted-foreground">
        {capital(words(task.deliverable))} · {task.calls.length} tool {task.calls.length === 1 ? "call" : "calls"}
        {task.reused === 0 && task.seconds != null && ` · ${task.seconds.toFixed(1)} s`}
        {task.reused > 0 && <span className="block text-warn">reused answer</span>}
      </span>
      <Handle type="source" position={Position.Right} isConnectable={false} />
    </button>
  );
}

function ColumnLabel({ data }: NodeProps<LabelNode>) {
  return <span className="text-xs font-medium whitespace-nowrap text-muted-foreground">{data.text}</span>;
}

const nodeTypes = { task: TaskBox, label: ColumnLabel };
const COLUMN = 300;
const ROW = 130;

/** Tasks in columns by dependency: what shares a column runs in parallel. */
export function TaskGraph({
  tasks,
  selected,
  onSelect,
}: {
  tasks: Task[];
  selected: string | null;
  onSelect: (id: string) => void;
}) {
  // The nodes are rebuilt from the trace, so the sizes React Flow measured are kept here.
  const [sizes, setSizes] = useState<Record<string, { width: number; height: number }>>({});
  const measure: OnNodesChange<TaskNode | LabelNode> = (changes) => {
    const found: [string, { width: number; height: number }][] = [];
    for (const change of changes) {
      if (change.type === "dimensions" && change.dimensions) found.push([change.id, change.dimensions]);
    }
    if (found.length) setSizes((now) => ({ ...now, ...Object.fromEntries(found) }));
  };
  const columns = levels(tasks);
  const tallest = Math.max(1, ...columns.map((c) => c.length));
  const nodes: (TaskNode | LabelNode)[] = columns.flatMap((column, x) => {
    const top = ((tallest - column.length) * ROW) / 2;
    const label: LabelNode = {
      id: `column-${x}`,
      type: "label",
      position: { x: x * COLUMN, y: top - 26 },
      data: { text: column.length > 1 ? `Step ${x + 1} · ${column.length} tasks in parallel` : `Step ${x + 1}` },
      selectable: false,
    };
    const boxes: TaskNode[] = column.map((id, y) => ({
      id,
      type: "task",
      position: { x: x * COLUMN, y: top + y * ROW },
      data: { task: tasks.find((t) => t.id === id)!, selected: id === selected, onSelect },
    }));
    return [label, ...boxes].map((node) => ({ ...node, measured: sizes[node.id] }));
  });
  const edges: Edge[] = tasks.flatMap((task) =>
    task.dependsOn.map((from) => ({
      id: `${from}-${task.id}`,
      source: from,
      target: task.id,
      animated: task.status === "running",
      focusable: false,
      markerEnd: { type: MarkerType.ArrowClosed },
    })),
  );
  return (
    <ReactFlow
      key={tasks.map((t) => t.id).join()}
      nodes={nodes}
      edges={edges}
      nodeTypes={nodeTypes}
      onNodesChange={measure}
      fitView
      fitViewOptions={{ maxZoom: 1, padding: 0.12 }}
      nodesDraggable={false}
      nodesConnectable={false}
      nodesFocusable={false}
      edgesFocusable={false}
      zoomOnScroll={false}
      preventScrolling={false}
      aria-label="Task graph"
    >
      <Background gap={24} />
    </ReactFlow>
  );
}

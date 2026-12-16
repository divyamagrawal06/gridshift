import type { Task } from './types';

/** Remove one task and unlink it from tasks that depended on it; dependents stay in the workflow. */
export function removeTask(tasks: Task[], id: string): Task[] {
  return tasks
    .filter(task => task.id !== id)
    .map(task => task.dependencies.includes(id) ? { ...task, dependencies: task.dependencies.filter(dep => dep !== id) } : task);
}

/** Checkpoint interval for a new task, kept within the API's 5–240 minute range. */
export function checkpointFor(durationMinutes: number): number {
  return Math.max(5, Math.min(30, durationMinutes));
}

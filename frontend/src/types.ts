export type Task = { id: string; title: string; duration_minutes: number; dependencies: string[]; deadline: string; priority: number; resources: string[]; requires_electricity: boolean; checkpoint_minutes: number; completed_minutes: number };
export type Outage = { id: string; start: string; end: string; status: 'planned' | 'confirmed' | 'historical'; scope: string; source: string; reason?: string };
export type Workflow = { horizon_start: string; horizon_hours: number; tasks: Task[]; outages: Outage[]; historical_hourly_risk: Record<number, number> };
export type Placement = { task_id: string; start: string; end: string; status: 'scheduled' | 'unscheduled'; reason?: string; checkpoint_minutes: number };
export type Schedule = { solver_status: string; placements: Placement[]; objective_score: number; explanation: string; generated_at: string };
export type Evaluation = { label: string; scenario_id: string; scenario_description: string; policies: { policy: string; scenario_id: string; completed_tasks: number; completed_rate_pct: number; lost_work_minutes: number; idle_minutes: number; deadline_violations: number }[] };

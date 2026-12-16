import type { Workflow } from '../types';

/** 08:00 India time on the given day, as an ISO string with the +05:30 offset. */
export function morningIst(day = new Date()): string {
  const ist = new Date(day.getTime() + 330 * 60_000);
  const date = ist.toISOString().slice(0, 10);
  return `${date}T08:00:00+05:30`;
}

/** A small business's working day: the sample workspace a first visit opens with. */
export function demoWorkflow(start = morningIst()): Workflow {
  const at = (minutes: number) => new Date(new Date(start).getTime() + minutes * 60_000).toISOString();
  return {
    horizon_start: start, horizon_hours: 10, historical_hourly_risk: {}, outages: [], tasks: [
      { id: 'prep', title: 'Prepare materials', duration_minutes: 45, dependencies: [], deadline: at(180), priority: 4, resources: ['Owner'], requires_electricity: false, checkpoint_minutes: 15, completed_minutes: 0 },
      { id: 'charge', title: 'Charge card machine & phone', duration_minutes: 30, dependencies: [], deadline: at(240), priority: 3, resources: ['Charger'], requires_electricity: true, checkpoint_minutes: 15, completed_minutes: 0 },
      { id: 'make', title: 'Machine work for orders', duration_minutes: 90, dependencies: ['prep'], deadline: at(300), priority: 5, resources: ['Owner', 'Machine'], requires_electricity: true, checkpoint_minutes: 30, completed_minutes: 0 },
      { id: 'pack', title: 'Pack finished orders', duration_minutes: 60, dependencies: ['make'], deadline: at(420), priority: 5, resources: ['Owner'], requires_electricity: false, checkpoint_minutes: 15, completed_minutes: 0 },
      { id: 'accounts', title: 'Update accounts', duration_minutes: 45, dependencies: [], deadline: at(480), priority: 2, resources: ['Owner'], requires_electricity: false, checkpoint_minutes: 15, completed_minutes: 0 },
      { id: 'deliver', title: 'Hand over deliveries', duration_minutes: 60, dependencies: ['pack'], deadline: at(540), priority: 4, resources: ['Helper'], requires_electricity: false, checkpoint_minutes: 30, completed_minutes: 0 },
      { id: 'messages', title: 'Reply to customer messages', duration_minutes: 30, dependencies: [], deadline: at(240), priority: 3, resources: ['Owner'], requires_electricity: false, checkpoint_minutes: 15, completed_minutes: 0 },
    ],
  };
}

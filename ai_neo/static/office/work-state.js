// Job ownership survives breaks; only physical availability drives movement.
export function isWorking(agent) {
  return agent.busy ?? Boolean(agent.task);
}

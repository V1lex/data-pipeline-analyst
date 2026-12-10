export function layoutProcessGraph({ states, transitions }) {
  const ids = new Map(states.map((state, index) => [state, `state-${index}`]));
  const outgoing = new Map(states.map(state => [state, new Map()]));
  const targets = new Set();
  for (const { source, target, condition } of transitions) {
    const destinations = outgoing.get(source);
    if (!destinations.has(target)) destinations.set(target, new Set());
    if (condition) destinations.get(target).add(condition);
    targets.add(target);
  }

  const nodes = [];
  const edges = [];
  let level = states.filter(state => !targets.has(state));
  for (let depth = 0; level.length; depth++) {
    const next = [];
    level.forEach((state, index) => {
      const source = ids.get(state);
      nodes.push({
        id: source,
        position: { x: (index - (level.length - 1) / 2) * 280, y: depth * 134 },
        data: { label: state },
      });
      for (const [destination, conditions] of outgoing.get(state)) {
        const target = ids.get(destination);
        const fullLabel = [...conditions].join(' / ');
        const label = fullLabel.length > 48 ? `${fullLabel.slice(0, 47)}…` : fullLabel;
        edges.push({ id: `${source}-${target}`, source, target, label });
        next.push(destination);
      }
    });
    level = next;
  }
  return { nodes, edges };
}

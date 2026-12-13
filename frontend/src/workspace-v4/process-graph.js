export function layoutProcessGraph({ states, transitions }) {
  const ids = new Map(states.map((state, index) => [state, `state-${index}`]));
  const outgoing = new Map(states.map(state => [state, new Map()]));
  const incoming = new Map(states.map(state => [state, 0]));
  for (const { source, target, condition } of transitions) {
    const destinations = outgoing.get(source);
    if (!destinations.has(target)) {
      destinations.set(target, new Set());
      incoming.set(target, incoming.get(target) + 1);
    }
    if (condition) destinations.get(target).add(condition);
  }

  const nodes = [];
  const edges = [];
  let level = states.filter(state => incoming.get(state) === 0);
  let y = 0;
  for (; level.length;) {
    const next = [];
    level.forEach((state, index) => {
      const source = ids.get(state);
      nodes.push({
        id: source,
        position: { x: (index - (level.length - 1) / 2) * 360, y },
        data: { label: state },
      });
      for (const [destination, conditions] of outgoing.get(state)) {
        const target = ids.get(destination);
        const fullLabel = [...conditions].join(' / ');
        const label = fullLabel.length > 48 ? `${fullLabel.slice(0, 47)}…` : fullLabel;
        edges.push({ id: `${source}-${target}`, source, target, label });
        incoming.set(destination, incoming.get(destination) - 1);
        if (incoming.get(destination) === 0) next.push(destination);
      }
    });
    const maxLength = Math.max(...level.map(state => state.length));
    y += Math.max(260, Math.ceil(maxLength / 18) * 22 + 140);
    level = next;
  }
  return { nodes, edges };
}

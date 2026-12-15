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
      for (const [destination] of outgoing.get(state)) {
        const target = ids.get(destination);
        for (const [index, transition] of transitions.entries()) {
          if (transition.source === state && transition.target === destination) {
            edges.push({ id: `edge-${index}`, source, target, label: transition.condition || '' });
          }
        }
        incoming.set(destination, incoming.get(destination) - 1);
        if (incoming.get(destination) === 0) next.push(destination);
      }
    });
    const maxLength = Math.max(...level.map(state => state.length));
    y += Math.max(260, Math.ceil(maxLength / 18) * 22 + 140);
    level = next;
  }
  const positions = new Map(nodes.map(node => [node.id, node.position]));
  const left = Math.min(...nodes.map(node => node.position.x));
  const right = Math.max(...nodes.map(node => node.position.x)) + 184;
  let lane = 0;
  for (const edge of edges) {
    const source = positions.get(edge.source);
    const target = positions.get(edge.target);
    const alternatives = edges.filter(other => other.source === edge.source && other.target === edge.target).length;
    if (alternatives > 1 || target.y - source.y > 300) {
      const side = lane % 2 === 0 ? 1 : -1;
      const distance = 160 + Math.floor(lane / 2) * 160;
      edge.type = 'routed';
      edge.data = { laneX: side > 0 ? right + distance : left - distance };
      lane++;
    } else if (edge.label || edges.filter(other => other.source === edge.source).length > 1 || edges.filter(other => other.target === edge.target).length > 1) {
      edge.type = 'localBranch';
    }
  }
  return { nodes, edges };
}

// Route long alternatives around the graph with smooth, individually terminating arrows.
export function routedProcessPath(sourceX, sourceY, targetX, targetY, laneX) {
  const bend = Math.min(90, Math.max(35, (targetY - sourceY) / 3));
  return `M ${sourceX} ${sourceY} C ${sourceX} ${sourceY + bend} ${laneX} ${sourceY + bend} ${laneX} ${sourceY + bend * 1.5} L ${laneX} ${targetY - bend * 1.5} C ${laneX} ${targetY - bend} ${targetX} ${targetY - bend} ${targetX} ${targetY}`;
}

import { useMemo } from 'react';
import { Background, Controls, MarkerType, Position, ReactFlow } from '@xyflow/react';
import { layoutProcessGraph } from '../workspace-v4/process-graph.js';
import '@xyflow/react/dist/style.css';

const edgeOptions = {
  markerEnd: { type: MarkerType.ArrowClosed },
  labelBgPadding: [6, 4],
  labelBgBorderRadius: 4,
  type: 'smoothstep',
};

export default function ProcessGraph({ graph, expanded = false }) {
  const { nodes, edges } = useMemo(() => {
    const layout = layoutProcessGraph(graph);
    return {
      nodes: layout.nodes.map(node => ({
        ...node, sourcePosition: Position.Bottom, targetPosition: Position.Top,
      })),
      edges: layout.edges,
    };
  }, [graph]);
  const height = (nodes.at(-1)?.position.y ?? 0) + 220;

  return <section className="pa-process-graph" aria-label="Схема процесса"
    style={{ '--pa-process-graph-height': `${height}px` }}>
    <ReactFlow nodes={nodes} edges={edges} defaultEdgeOptions={edgeOptions}
      fitView fitViewOptions={{ padding: 0.18, maxZoom: 1, ...(expanded ? { minZoom: 0.9 } : {}) }} minZoom={0.05} maxZoom={2.5}
      nodesDraggable={false} nodesConnectable={false} elementsSelectable={false}
      nodesFocusable={false} edgesFocusable={false} deleteKeyCode={null}
      zoomOnScroll={false} preventScrolling={false} attributionPosition="bottom-right">
      <Background gap={20} color="#dce3ed"/>
      <Controls showInteractive={false}/>
    </ReactFlow>
  </section>;
}

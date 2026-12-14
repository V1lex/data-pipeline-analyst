import { useMemo } from 'react';
import { Background, BaseEdge, Controls, EdgeLabelRenderer, MarkerType, Position, ReactFlow, getBezierPath } from '@xyflow/react';
import { layoutProcessGraph } from '../workspace-v4/process-graph.js';
import '@xyflow/react/dist/style.css';

const edgeOptions = {
  markerEnd: { type: MarkerType.ArrowClosed },
  labelBgPadding: [6, 4],
  labelBgBorderRadius: 4,
  type: 'smoothstep',
  style: { stroke: '#66645c', strokeWidth: 1.8 },
};

function RoutedEdge({ id, sourceX, sourceY, targetX, targetY, data, label, markerEnd, style }) {
  const laneX = data.laneX;
  const path = `M ${sourceX} ${sourceY} L ${sourceX} ${sourceY + 35} L ${laneX} ${sourceY + 35} L ${laneX} ${targetY - 35} L ${targetX} ${targetY - 35} L ${targetX} ${targetY}`;
  return <><BaseEdge id={id} path={path} markerEnd={markerEnd} style={style}/>{label && <EdgeLabelRenderer><div className="pa-process-edge-label" style={{ transform: `translate(-50%, -50%) translate(${laneX}px, ${sourceY + 75}px)` }}>{label}</div></EdgeLabelRenderer>}</>;
}

function LocalBranch({ id, sourceX, sourceY, targetX, targetY, label, markerEnd, style }) {
  const [path, labelX, labelY] = getBezierPath({ sourceX, sourceY, targetX, targetY, sourcePosition: Position.Bottom, targetPosition: Position.Top });
  return <><BaseEdge id={id} path={path} markerEnd={markerEnd} style={style}/><EdgeLabelRenderer><div className="pa-process-edge-label" style={{ transform: `translate(-50%, -50%) translate(${labelX}px, ${labelY}px)` }}>{label}</div></EdgeLabelRenderer></>;
}

const edgeTypes = { routed: RoutedEdge, localBranch: LocalBranch };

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
    <ReactFlow nodes={nodes} edges={edges} edgeTypes={edgeTypes} defaultEdgeOptions={edgeOptions}
      fitView fitViewOptions={{ padding: 0.18, maxZoom: 1, ...(expanded ? { minZoom: 0.9 } : {}) }} minZoom={0.05} maxZoom={2.5}
      nodesDraggable={false} nodesConnectable={false} elementsSelectable={false}
      nodesFocusable={false} edgesFocusable={false} deleteKeyCode={null}
      zoomOnScroll={false} preventScrolling={false} attributionPosition="bottom-right">
      <Background gap={20} color="#dce3ed"/>
      <Controls showInteractive={false}/>
    </ReactFlow>
  </section>;
}

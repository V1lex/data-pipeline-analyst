import { useMemo } from 'react';
import { Background, BaseEdge, Controls, EdgeLabelRenderer, MarkerType, Position, ReactFlow, getBezierPath } from '@xyflow/react';
import { layoutProcessGraph, routedProcessPath } from '../workspace-v4/process-graph.js';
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
  const path = routedProcessPath(sourceX, sourceY, targetX, targetY, laneX);
  return <><BaseEdge id={id} path={path} markerEnd={markerEnd} style={style}/>{label && <EdgeLabelRenderer><div className="pa-process-edge-label" style={{ transform: `translate(-50%, -50%) translate(${laneX}px, ${sourceY + 75}px)` }}>{label}</div></EdgeLabelRenderer>}</>;
}

function LocalBranch({ id, sourceX, sourceY, targetX, targetY, label, markerEnd, style }) {
  const [path, labelX, labelY] = getBezierPath({ sourceX, sourceY, targetX, targetY, sourcePosition: Position.Bottom, targetPosition: Position.Top });
  return <><BaseEdge id={id} path={path} markerEnd={markerEnd} style={style}/>{label && <EdgeLabelRenderer><div className="pa-process-edge-label" style={{ transform: `translate(-50%, -50%) translate(${labelX}px, ${labelY}px)` }}>{label}</div></EdgeLabelRenderer>}</>;
}

const edgeTypes = { routed: RoutedEdge, localBranch: LocalBranch };

export default function ProcessGraph({ graph, expanded = false }) {
  const { nodes, edges } = useMemo(() => {
    const layout = layoutProcessGraph(graph);
    // React Flow normally fits only node bounds, so include invisible bounds for
    // routed curves and their labels to keep them inside the initial viewport.
    const lanes = layout.edges.filter(edge => edge.type === 'routed').map(edge => edge.data.laneX);
    const extentNodes = lanes.length ? [Math.min(...lanes) - 120, Math.max(...lanes) + 120].map((x, index) => ({
      id: `route-extent-${index}`, position: { x, y: 0 }, data: { label: '' },
      draggable: false, selectable: false, focusable: false, ariaHidden: true,
      style: { width: 1, height: 1, minWidth: 1, padding: 0, border: 0, opacity: 0, pointerEvents: 'none' },
    })) : [];
    return {
      nodes: [...layout.nodes.map(node => ({
        ...node, sourcePosition: Position.Bottom, targetPosition: Position.Top,
      })), ...extentNodes],
      edges: layout.edges,
    };
  }, [graph]);
  const height = Math.max(0, ...nodes.map(node => node.position.y)) + 220;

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

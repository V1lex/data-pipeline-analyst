import assert from 'node:assert/strict';
import test from 'node:test';
import { layoutProcessGraph } from './process-graph.js';

test('lays out states by their transitions, with sibling outcomes on the same row', () => {
  const graph = {
    states: ['Ошибка', 'Проверка', 'Файл получен', 'Успех'],
    transitions: [
      { source: 'Файл получен', target: 'Проверка' },
      { source: 'Проверка', target: 'Успех', condition: 'формат правильный' },
      { source: 'Проверка', target: 'Ошибка', condition: 'формат неверный' },
      { source: 'Проверка', target: 'Ошибка', condition: 'файл пустой' },
    ],
  };

  const { nodes, edges } = layoutProcessGraph(graph);
  assert.deepEqual(nodes.map(node => node.data.label), ['Файл получен', 'Проверка', 'Успех', 'Ошибка']);
  assert.ok(nodes[0].position.y < nodes[1].position.y);
  assert.equal(nodes[2].position.y, nodes[3].position.y);
  assert.ok(nodes[2].position.x < nodes[3].position.x);
  assert.deepEqual(edges.map(edge => edge.label), ['', 'формат правильный', 'формат неверный / файл пустой']);
});

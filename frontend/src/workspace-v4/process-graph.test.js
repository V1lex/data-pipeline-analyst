import assert from 'node:assert/strict';
import test from 'node:test';
import { layoutProcessGraph } from './process-graph.js';

test('leaves room between long state labels and transition labels', () => {
  const graph = { states: ['Получение технического идентификатора файла и проверка, загружался ли он ранее', 'Отправка сообщения об успешной загрузке'], transitions: [
    { source: 'Получение технического идентификатора файла и проверка, загружался ли он ранее', target: 'Отправка сообщения об успешной загрузке', condition: 'Файл уже загружался' },
  ] };
  const { nodes } = layoutProcessGraph(graph);
  assert.ok(nodes[1].position.y - nodes[0].position.y >= 260);
});

test('draws a merged state only once and keeps all incoming edges', () => {
  const graph = { states: ['start', 'left', 'right', 'finish'], transitions: [
    { source: 'start', target: 'left' }, { source: 'start', target: 'right' },
    { source: 'left', target: 'finish' }, { source: 'right', target: 'finish' },
  ] };
  const { nodes, edges } = layoutProcessGraph(graph);
  assert.equal(nodes.length, 4);
  assert.equal(new Set(nodes.map(node => node.id)).size, 4);
  assert.equal(edges.length, 4);
});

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

import assert from 'node:assert/strict';
import test from 'node:test';
import { layoutProcessGraph, routedProcessPath } from './process-graph.js';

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
  assert.deepEqual(edges.map(edge => edge.label), ['', 'формат правильный', 'формат неверный', 'файл пустой']);
});

test('preserves long conditions and routes shortcuts outside intermediate nodes', () => {
  const condition = 'файл уже загружался: отправить подтверждение и завершить обработку';
  const graph = { states: ['start', 'middle', 'finish'], transitions: [
    { source: 'start', target: 'middle' },
    { source: 'middle', target: 'finish' },
    { source: 'start', target: 'finish', condition },
  ] };
  const { edges } = layoutProcessGraph(graph);
  const shortcut = edges.find(edge => edge.label === condition);
  assert.ok(shortcut);
  assert.equal(shortcut.type, 'routed');
  assert.ok(shortcut.data.laneX > 184);
});

test('routes alternatives to the same destination along separate lanes', () => {
  const graph = { states: ['start', 'finish'], transitions: [
    { source: 'start', target: 'finish', condition: 'успех' },
    { source: 'start', target: 'finish', condition: 'ошибка' },
  ] };
  const { edges } = layoutProcessGraph(graph);
  assert.equal(edges.length, 2);
  assert.notEqual(edges[0].id, edges[1].id);
  assert.notEqual(edges[0].data.laneX, edges[1].data.laneX);
});

test('keeps ordinary conditional branches close to their source and destination', () => {
  const graph = { states: ['проверка', 'успех', 'ошибка'], transitions: [
    { source: 'проверка', target: 'успех', condition: 'успешно' },
    { source: 'проверка', target: 'ошибка', condition: 'ошибка' },
  ] };
  const { edges } = layoutProcessGraph(graph);
  assert.ok(edges.every(edge => edge.type === 'localBranch'));
});

test('all branches and incoming merges use curves even without labels', () => {
  const graph = { states: ['start', 'left', 'right', 'finish'], transitions: [
    { source: 'start', target: 'left' }, { source: 'start', target: 'right' },
    { source: 'left', target: 'finish' }, { source: 'right', target: 'finish' },
  ] };
  const { edges } = layoutProcessGraph(graph);
  assert.ok(edges.every(edge => ['routed', 'localBranch'].includes(edge.type)));
});


test('long branches bend smoothly and end at their target node', () => {
  const path = routedProcessPath(100, 40, 100, 900, 420);
  assert.match(path, /^M 100 40 C /);
  assert.match(path, / C .* 100 900$/);
  assert.doesNotMatch(path, /L 100 8\d\d L/);
});

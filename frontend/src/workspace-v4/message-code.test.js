import assert from 'node:assert/strict';
import test from 'node:test';
import { splitMessageCode } from './message-code.js';

test('separates historical python code from the surrounding message', () => {
  assert.deepEqual(splitMessageCode('Готово\n```python\nprint(1)\n```\nКонец'), [
    { type: 'text', value: 'Готово\n' },
    { type: 'code', value: 'print(1)\n' },
    { type: 'text', value: '\nКонец' },
  ]);
});

test('leaves other fenced text and ordinary messages untouched', () => {
  assert.deepEqual(splitMessageCode('```json\n{}\n```'), [{ type: 'text', value: '```json\n{}\n```' }]);
});

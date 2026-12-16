import test from 'node:test';
import assert from 'node:assert/strict';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { createServer } from 'vite';

test('chat renders while no code has been generated', async () => {
  const server = await createServer({ configFile: false, esbuild: { jsx: 'automatic' }, server: { middlewareMode: true }, appType: 'custom', logLevel: 'silent' });
  try {
    const { default: ContextualArtifacts } = await server.ssrLoadModule('/src/workspace-v4/sections/contextual-artifacts/ContextualArtifacts.jsx');
    assert.equal(renderToStaticMarkup(React.createElement(ContextualArtifacts, { spec: null, generated: null, processCode: null })), '');
    assert.equal(renderToStaticMarkup(React.createElement(ContextualArtifacts, { spec: { id: 's1', artifacts: [] }, generated: null })), '');
    const result = renderToStaticMarkup(React.createElement(ContextualArtifacts, { spec: { id: 's1' }, generated: { spec_id: 's1', artifact_id: 'a1', filename: 'result.py' } }));
    assert.match(result, /result\.py/);
    assert.match(result, /specifications\/s1\/artifacts\/a1/);
  } finally { await server.close(); }
});

test('completed code does not repeat TLC status after the download', async () => {
  const server = await createServer({ configFile: false, esbuild: { jsx: 'automatic' }, server: { middlewareMode: true }, appType: 'custom', logLevel: 'silent' });
  try {
    const { default: WorkflowActions } = await server.ssrLoadModule('/src/workspace-v4/WorkflowActions.jsx');
    const state = { spec: { artifacts: [{ filename: 'result.py' }] } };
    const view = { snapshot: {}, verified: true, verdict: { status: 'PROPERTY_HOLDS' } };
    const html = renderToStaticMarkup(React.createElement(WorkflowActions, { state, view }));
    assert.doesNotMatch(html, /TLC/);
    assert.doesNotMatch(html, /Получить код/);
  } finally { await server.close(); }
});

test('approval and code buttons are hidden while graph questions remain', async () => {
  const server = await createServer({ configFile: false, esbuild: { jsx: 'automatic' }, server: { middlewareMode: true }, appType: 'custom', logLevel: 'silent' });
  try {
    const { default: WorkflowActions } = await server.ssrLoadModule('/src/workspace-v4/WorkflowActions.jsx');
    const state = {};
    const view = { snapshot: { process_graph: {}, process_approved: true, process_verification: { status: 'PROPERTY_HOLDS' }, last_response: { clarification_questions: [{ question: 'Какие условия?' }] } } };
    const html = renderToStaticMarkup(React.createElement(WorkflowActions, { state, view }));
    assert.doesNotMatch(html, /Получить код|Да, я согласен/);
  } finally { await server.close(); }
});

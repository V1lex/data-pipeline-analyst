import test from 'node:test';
import assert from 'node:assert/strict';
import { WorkspaceController, selectWorkspace } from './state.js';
import { File } from 'node:buffer';

test('sends documents in the same conversation without a command', async () => {
  const project = { id: 'p1', name: 'Test', messages: [], specifications: [] };
  let documentSent = false;
  const api = async (path, options = {}) => {
    if (path === '/projects') return project;
    if (path === '/projects/p1/documents') {
      documentSent = true;
      assert.equal(options.body.get('content'), 'Прочитай схему');
      assert.equal(options.body.get('file').name, 'diagram.pdf');
      return { response: { message: 'Прочитал' } };
    }
    return project;
  };
  const store = new WorkspaceController({ api, uuid: () => 'file-1' });
  store.attachFiles([new File(['%PDF-1.7'], 'diagram.pdf')]);
  store.setText('Прочитай схему');
  await store.send();
  assert.equal(documentSent, true);
  assert.equal(store.getSnapshot().attachments.length, 0);
  assert.equal(store.getSnapshot().error, '');
});

test('first message uploads attached sources before asking the analyst', async () => {
  const calls = [];
  const project = { id: 'p1', name: 'Test', messages: [], specifications: [] };
  const api = async (path, options = {}) => {
    calls.push([path, options.method]);
    if (path === '/projects') return project;
    if (path.endsWith('/sources') && options.method === 'POST') return { id: 'f1' };
    if (path.endsWith('/sources/selection') && options.method === 'GET') return [];
    if (path.endsWith('/sources/selection') && options.method === 'PUT') {
      assert.deepEqual(options.body.file_ids, ['f1']); return [{ id: 'f1' }];
    }
    if (path.endsWith('/messages')) { assert.deepEqual(options.body.file_ids, ['f1']); return {}; }
    return project;
  };
  const store = new WorkspaceController({ api, uuid: () => 'attachment-1' });
  store.attachFiles([new File(['city\nMoscow'], 'data.csv')]);
  store.setText('Проанализируй');
  await store.send();
  assert.deepEqual(calls.slice(0, 5).map(([path]) => path), ['/projects', '/projects/p1/sources', '/projects/p1/sources/selection', '/projects/p1/sources/selection', '/projects/p1/messages']);
  assert.equal(store.getSnapshot().attachments.length, 0);
});

function deferred() {
  let resolve;
  const promise = new Promise(r => { resolve = r; });
  return { promise, resolve };
}
function backend() {
  const projects = [];
  const specs = new Map();
  const attempts = [];
  let failMessage = false;
  let generationError = null;
  const api = async (path, options = {}) => {
    if (path === '/projects' && options.method === 'POST') {
      const project = { id: `p${projects.length + 1}`, name: options.body.name, messages: [], specifications: [], analyst: {} };
      projects.push(project);
      return structuredClone(project);
    }
    if (path === '/projects') return structuredClone(projects);
    const turn = path.match(/^\/projects\/(\w+)\/messages$/);
    if (turn) {
      if (failMessage) { failMessage = false; throw Object.assign(new Error('Уточните путь'), { code: 'NEEDS_CLARIFICATION', details: { questions: ['Где лежат заказы?'] } }); }
      const project = projects.find(p => p.id === turn[1]);
      project.messages.push({ id: 'u1', role: 'user', content: options.body.content }, { id: 'a1', role: 'assistant', content: 'Уточним данные.' });
      return {};
    }
    const project = path.match(/^\/projects\/(\w+)$/);
    if (project) return structuredClone(projects.find(p => p.id === project[1]));
    const generation = path.match(/^\/specifications\/(\w+)\/generate$/);
    if (generation) {
      attempts.push(options.body.request_id);
      if (generationError) { const error = generationError; generationError = null; throw error; }
      return { spec_id: generation[1], artifact_id: 'a1', filename: 'pipeline.py', content: 'print(1)', answer: 'Готово' };
    }
    const spec = path.match(/^\/specifications\/(\w+)$/);
    if (spec) return structuredClone(specs.get(spec[1]));
    throw new Error(`Unexpected API path ${path}`);
  };
  return { api, projects, specs, attempts, failMessage: () => { failMessage = true; }, failGeneration: error => { generationError = error; } };
}
function verified(id = 's1', project_id = 'p1') {
  return { id, project_id, version: 1, status: 'APPROVED', context_json: { pipeline_specification: { steps: [{ id: 'read' }] } }, artifacts: [], verifications: [{ id: 'run1', status: 'FINISHED', result_json: { status: 'PROPERTY_HOLDS', engine: 'TLC' } }] };
}

test('complete draft without questions can proceed despite a pessimistic model flag', () => {
  const project = { analyst: { state: 'draft_complete', last_response: { is_complete: false, clarification_questions: [] } } };
  assert.equal(selectWorkspace({ project }).canBuild, true);
  project.analyst.last_response.clarification_questions = [{ question: 'Уточните источник' }];
  assert.equal(selectWorkspace({ project }).canBuild, false);
});

test('opening an unfinished complete code request resumes automatically', async () => {
  let built = false;
  const project = { id: 'p1', messages: [{ role: 'user', content: 'Подготовь PySpark-код' }], specifications: [], analyst: { state: 'draft_complete', current_draft: { steps: [] }, last_response: { is_complete: false, clarification_questions: [] } } };
  const api = async (path, options = {}) => {
    if (path === '/projects/p1') return project;
    if (path === '/projects/p1/specifications/build') { built = true; return { id: 's1', status: 'DRAFT' }; }
    if (path.endsWith('/approve') || path.endsWith('/verify')) return {};
    if (path === '/specifications/s1') return verified();
    if (path.endsWith('/generate')) return { spec_id: 's1', filename: 'result.py' };
    throw new Error(path);
  };
  const store = new WorkspaceController({ api, uuid: () => 'request-1', wait: async () => {} });
  await store.selectProject('p1');
  assert.equal(built, true);
  assert.equal(store.getSnapshot().generated?.filename, 'result.py');
});

test('opening a verified specification without a file resumes generation without rebuilding or rechecking', async () => {
  const calls = [];
  const project = { id: 'p1', messages: [{ id: 'u1', role: 'user', content: 'Подготовь PySpark-код' }], specifications: [{ id: 's1' }], analyst: { state: 'draft_complete', current_draft: { steps: [] }, last_response: { is_complete: true } } };
  const api = async (path, options = {}) => {
    calls.push(`${options.method || 'GET'} ${path}`);
    if (path === '/projects/p1') return project;
    if (path === '/specifications/s1') return { ...verified(), context_json: { ...verified().context_json, messages: [{ id: 'u1', role: 'user' }] } };
    if (path === '/specifications/s1/generate') return { spec_id: 's1', filename: 'result.py' };
    throw new Error(path);
  };
  const store = new WorkspaceController({ api, uuid: () => 'request-1', wait: async () => {} });
  await store.selectProject('p1');
  assert.equal(store.getSnapshot().generated?.filename, 'result.py');
  assert.ok(!calls.some(call => call.includes('/build') || call.includes('/verify')));
});

test('does not resume an older specification after user requirements change', async () => {
  let generated = false;
  const project = { id: 'p1', messages: [{ id: 'u1', role: 'user', content: 'Подготовь PySpark' }, { id: 'u2', role: 'user', content: 'Поменяй фильтр' }], specifications: [{ id: 's1' }], analyst: {} };
  const spec = { ...verified(), context_json: { ...verified().context_json, messages: [{ id: 'u1', role: 'user' }] } };
  const api = async path => {
    if (path === '/projects/p1') return project;
    if (path === '/specifications/s1') return spec;
    if (path.endsWith('/generate')) { generated = true; return {}; }
    throw new Error(path);
  };
  await new WorkspaceController({ api, uuid: () => 'request-1' }).selectProject('p1');
  assert.equal(generated, false);
});

test('resuming after a network interruption reuses the same generation request', async () => {
  const saved = new Map();
  const storage = { getItem: key => saved.get(key), setItem: (key, value) => saved.set(key, value), removeItem: key => saved.delete(key) };
  const project = { id: 'p1', messages: [{ id: 'u1', role: 'user', content: 'Подготовь PySpark' }], specifications: [{ id: 's1' }], analyst: {} };
  const spec = { ...verified(), context_json: { ...verified().context_json, messages: [{ id: 'u1', role: 'user' }] } };
  const ids = [];
  const api = async (path, options = {}) => {
    if (path === '/projects/p1') return project;
    if (path === '/specifications/s1') return spec;
    if (path.endsWith('/generate')) { ids.push(options.body.request_id); if (ids.length === 1) throw new Error('network'); return { spec_id: 's1', filename: 'result.py' }; }
    throw new Error(path);
  };
  await new WorkspaceController({ api, storage, uuid: () => 'first-id' }).selectProject('p1');
  await new WorkspaceController({ api, storage, uuid: () => 'second-id' }).selectProject('p1');
  assert.deepEqual(ids, ['first-id', 'first-id']);
});

test('requested PySpark automatically builds, verifies and generates after a complete draft', async () => {
  const calls = [];
  const project = { id: 'p1', name: 'Test', messages: [], specifications: [], analyst: { state: 'draft_complete', current_draft: { steps: [{ id: 'read' }] }, last_response: { is_complete: true } } };
  const api = async (path, options = {}) => {
    calls.push(`${options.method || 'GET'} ${path}`);
    if (path === '/projects' && options.method === 'POST') return { ...project, analyst: {} };
    if (path === '/projects/p1/messages') return { response: { message: 'Готовлю схему', is_complete: true }, state: 'draft_complete' };
    if (path === '/projects/p1') return project;
    if (path === '/projects/p1/specifications/build') return { id: 's1', status: 'DRAFT' };
    if (path === '/specifications/s1/approve') return { id: 's1', status: 'APPROVED' };
    if (path === '/specifications/s1/verify') return { id: 'run1', status: 'QUEUED' };
    if (path === '/specifications/s1') return verified();
    if (path === '/specifications/s1/generate') return { spec_id: 's1', artifact_id: 'a1', filename: 'result.py', content: 'print(1)' };
    throw new Error(`Unexpected ${path}`);
  };
  const store = new WorkspaceController({ api, uuid: () => 'request-1', wait: async () => {} });
  store.setText('Подготовь PySpark-код для таблиц');
  await store.send();
  assert.ok(calls.includes('POST /projects/p1/specifications/build'));
  assert.ok(calls.includes('POST /specifications/s1/approve'));
  assert.ok(calls.includes('POST /specifications/s1/verify'));
  assert.ok(calls.includes('POST /specifications/s1/generate'));
  assert.equal(store.getSnapshot().generated?.filename, 'result.py');
});

test('automatic flow never generates when TLC reports a violation', async () => {
  let generated = false;
  const project = { id: 'p1', name: 'Test', messages: [], specifications: [], analyst: { state: 'draft_complete', current_draft: { steps: [] }, last_response: { is_complete: true } } };
  const api = async (path, options = {}) => {
    if (path === '/projects' && options.method === 'POST') return project;
    if (path === '/projects/p1/messages') return { response: { message: 'Готово', is_complete: true }, state: 'draft_complete' };
    if (path === '/projects/p1') return project;
    if (path === '/projects/p1/specifications/build') return { id: 's1', status: 'DRAFT' };
    if (path.endsWith('/approve') || path.endsWith('/verify')) return {};
    if (path === '/specifications/s1') return { ...verified(), verifications: [{ id: 'run1', status: 'FINISHED', result_json: { status: 'PROPERTY_VIOLATED' } }] };
    if (path.endsWith('/generate')) { generated = true; return {}; }
    throw new Error(path);
  };
  const store = new WorkspaceController({ api, uuid: () => 'request-1', wait: async () => {} });
  store.setText('Напиши PySpark');
  await store.send();
  assert.equal(generated, false);
  assert.match(store.getSnapshot().error, /провер/i);
});

test('remembers a code request while analyst asks a clarification', async () => {
  let turn = 0;
  let built = false;
  const project = { id: 'p1', name: 'Test', messages: [], specifications: [], analyst: {} };
  const api = async (path, options = {}) => {
    if (path === '/projects' && options.method === 'POST') return project;
    if (path === '/projects/p1/messages') { turn++; return { response: { message: 'Ответ', is_complete: turn > 1 }, state: turn > 1 ? 'draft_complete' : 'clarification' }; }
    if (path === '/projects/p1') return { ...project, analyst: { state: turn > 1 ? 'draft_complete' : 'clarification', current_draft: { steps: [] }, last_response: { is_complete: turn > 1 } } };
    if (path === '/projects/p1/specifications/build') { built = true; return { id: 's1', status: 'DRAFT' }; }
    if (path.endsWith('/approve') || path.endsWith('/verify')) return {};
    if (path === '/specifications/s1') return verified();
    if (path.endsWith('/generate')) return { spec_id: 's1', filename: 'result.py' };
    throw new Error(path);
  };
  const store = new WorkspaceController({ api, uuid: () => 'request-1', wait: async () => {} });
  store.setText('Напиши PySpark');
  await store.send();
  assert.equal(built, false);
  store.setText('Да, использовать CSV');
  await store.send();
  assert.equal(built, true);
});

test('first message creates a conversation and displays the persisted answer', async () => {
  const db = backend();
  const store = new WorkspaceController({ api: db.api, storage: null });
  store.setText('Посчитай выручку по городам');
  await store.send();
  assert.equal(store.getSnapshot().projectId, 'p1');
  assert.equal(store.getSnapshot().project.messages.at(-1).content, 'Уточним данные.');
  assert.equal(store.getSnapshot().text, '');
  assert.equal(store.getSnapshot().projects.length, 1);
  assert.equal(store.getSnapshot().pendingMessage, null);
});

test('new conversation title shortens a long first message at a word boundary', async () => {
  const db = backend();
  const store = new WorkspaceController({ api: db.api });
  const message = 'Соедини заказы с ценами и посчитай общую выручку по каждому городу';
  store.setText(message);
  await store.send();
  assert.ok(db.projects[0].name.length <= 45);
  assert.ok(db.projects[0].name.endsWith('…'));
  assert.ok(message.startsWith(db.projects[0].name.slice(0, -1)));
});

test('failed first turn keeps the text and retries inside the same created project', async () => {
  const db = backend();
  const store = new WorkspaceController({ api: db.api, storage: null });
  db.failMessage();
  store.setText('Выручка по городам');
  await store.send();
  assert.equal(store.getSnapshot().projectId, 'p1');
  assert.equal(store.getSnapshot().text, 'Выручка по городам');
  assert.match(store.getSnapshot().error, /Где лежат заказы/);
  assert.equal(store.getSnapshot().busy, '');
  await store.send();
  assert.equal(db.projects.length, 1);
  assert.equal(store.getSnapshot().project.messages.filter(m => m.role === 'user').length, 1);
});

test('out-of-order project reads cannot replace the selected conversation', async () => {
  const slow = deferred();
  const api = async path => path === '/projects/old' ? slow.promise : { id: 'new', name: 'New', messages: [], specifications: [] };
  const store = new WorkspaceController({ api, storage: null });
  const first = store.selectProject('old');
  await store.selectProject('new');
  slow.resolve({ id: 'old', name: 'Old', messages: [], specifications: [] });
  await first;
  assert.equal(store.getSnapshot().project.id, 'new');
  assert.equal(store.getSnapshot().projectId, 'new');
});

test('historical specification without a pipeline context never shows the current draft', async () => {
  const db = backend();
  db.projects.push({ id: 'p1', name: 'P', messages: [], analyst: { current_draft: { steps: [{id:'latest'}] } }, specifications: [{ id: 'old' }] });
  db.specs.set('old', { id: 'old', version: 1, status: 'APPROVED', context_json: null, verifications: [], artifacts: [] });
  const store = new WorkspaceController({ api: db.api, storage: null });
  await store.selectProject('p1');
  assert.equal(selectWorkspace(store.getSnapshot()).pipeline, null);
  await store.selectSpecification(null);
  assert.equal(selectWorkspace(store.getSnapshot()).pipeline.steps[0].id, 'latest');
});

test('ambiguous generation failure keeps UUID, recorded failure rotates it on next action', async () => {
  const db = backend();
  db.projects.push({ id: 'p1', name: 'P', messages: [], specifications: [{id:'s1'}] });
  db.specs.set('s1', verified());
  let sequence = 0;
  const store = new WorkspaceController({ api: db.api, storage: null, uuid: () => `request-${++sequence}` });
  await store.selectProject('p1');
  db.failGeneration(new TypeError('Network response lost'));
  await store.generate();
  assert.equal(store.getSnapshot().generated, null);
  db.failGeneration(Object.assign(new Error('Saved provider failure'), { code: 'LLM_TRANSIENT_ERROR' }));
  await store.generate();
  await store.generate();
  assert.deepEqual(db.attempts, ['request-1', 'request-1', 'request-2']);
  assert.equal(store.getSnapshot().generated.spec_id, 's1');
});

test('generation action is blocked for queued verification and unapproved specifications', async () => {
  const db = backend();
  db.projects.push({ id: 'p1', name: 'P', messages: [], specifications: [{id:'s1'}] });
  const spec = verified();
  spec.verifications.push({ id: 'run2', status: 'QUEUED' });
  db.specs.set('s1', spec);
  const store = new WorkspaceController({ api: db.api, storage: null });
  await store.selectProject('p1');
  assert.equal(selectWorkspace(store.getSnapshot()).verified, false);
  await store.generate();
  assert.equal(db.attempts.length, 0);
});

test('new dialogue clears selected version, draft text and stored selection', async () => {
  const db = backend();
  db.projects.push({ id: 'p1', name: 'P', messages: [], specifications: [] });
  const values = new Map();
  const storage = { getItem: key => values.get(key), setItem: (key,value) => values.set(key,value), removeItem: key => values.delete(key) };
  const store = new WorkspaceController({ api: db.api, storage });
  await store.selectProject('p1');
  store.setText('old unsent text');
  store.newConversation();
  assert.equal(store.getSnapshot().projectId, null);
  assert.equal(store.getSnapshot().specId, null);
  assert.equal(store.getSnapshot().text, '');
  assert.equal(values.size, 0);
});

test('an acknowledged message is never reposted after history refresh fails', async () => {
  const db = backend();
  let failRead = true;
  const api = async (path, options) => {
    if (path === '/projects/p1' && failRead) { failRead = false; throw new TypeError('Read failed after committed turn'); }
    return db.api(path, options);
  };
  const store = new WorkspaceController({ api, storage: null });
  store.setText('Согласованные данные');
  await store.send();
  assert.equal(store.getSnapshot().text, '');
  await store.send();
  assert.equal(db.projects[0].messages.filter(m => m.role === 'user').length, 1);
});

test('storage acknowledgment failure keeps the generation UUID for recovery', async () => {
  const db = backend();
  db.projects.push({id:'p1',name:'P',messages:[],specifications:[{id:'s1'}]});
  db.specs.set('s1',verified());
  let number = 0;
  const store = new WorkspaceController({ api:db.api,storage:null,uuid:()=>`request-${++number}` });
  await store.selectProject('p1');
  db.failGeneration(Object.assign(new Error('Storage ACK failed'), {code:'STORAGE_ERROR'}));
  await store.generate();
  await store.generate();
  assert.deepEqual(db.attempts,['request-1','request-1']);
});

test('a delayed project list preserves conversations created while the list was loading', async () => {
  const db=backend();
  const oldList=deferred();
  const api=(path,options)=>path==='/projects' && !options ? oldList.promise : db.api(path,options);
  const store=new WorkspaceController({api,storage:null});
  const loading=store.loadProjects();
  store.setText('Новый диалог');
  await store.send();
  oldList.resolve([{id:'older',name:'Older project'}]);
  await loading;
  assert.deepEqual(new Set(store.getSnapshot().projects.map(p=>p.id)),new Set(['p1','older']));
});

test('rename updates persisted selected title without replacing its messages or version', async () => {
  const db=backend();
  db.projects.push({id:'p1',name:'Old',messages:[{id:'m1',content:'Keep me'}],specifications:[{id:'s1'}]});
  db.specs.set('s1',verified());
  const api=async(path,options)=>{
    if(path==='/projects/p1' && options?.method==='PATCH') { db.projects[0].name=options.body.name; return {id:'p1',name:options.body.name}; }
    return db.api(path,options);
  };
  const store=new WorkspaceController({api});
  await store.loadProjects(); await store.selectProject('p1');
  assert.equal(await store.renameProject('p1','  New  '),true);
  assert.equal(store.getSnapshot().projects[0].name,'New');
  assert.equal(store.getSnapshot().project.name,'New');
  assert.equal(store.getSnapshot().project.messages[0].content,'Keep me');
  assert.equal(store.getSnapshot().spec.id,'s1');
});

test('failed rename or delete keeps the saved conversation and draft intact', async () => {
  const db=backend(); db.projects.push({id:'p1',name:'Old',messages:[],specifications:[]});
  const api=(path,options)=>options?.method ? Promise.reject(new Error('Storage unavailable')) : db.api(path,options);
  const store=new WorkspaceController({api});
  await store.loadProjects(); await store.selectProject('p1'); store.setText('Unsent');
  assert.equal(await store.renameProject('p1','New'),false);
  assert.equal(await store.deleteProject('p1'),false);
  assert.equal(store.getSnapshot().project.name,'Old');
  assert.equal(store.getSnapshot().projects.length,1);
  assert.equal(store.getSnapshot().text,'Unsent');
});

test('delete current conversation clears its selection, version, draft and local restore key', async () => {
  const db=backend(); db.projects.push({id:'p1',name:'P',messages:[],specifications:[{id:'s1'}]}); db.specs.set('s1',verified());
  const values=new Map(); const storage={setItem:(k,v)=>values.set(k,v),getItem:k=>values.get(k),removeItem:k=>values.delete(k)};
  const api=(path,options)=>options?.method==='DELETE' ? Promise.resolve({id:'p1'}) : db.api(path,options);
  const store=new WorkspaceController({api,storage});
  await store.loadProjects(); await store.selectProject('p1'); store.setText('old draft');
  assert.equal(await store.deleteProject('p1'),true);
  const state=store.getSnapshot();
  assert.equal(state.projectId,null); assert.equal(state.project,null); assert.equal(state.spec,null);
  assert.equal(state.projects.length,0); assert.equal(state.text,''); assert.equal(values.size,0);
});

test('stale project lists cannot resurrect deleted chats or undo a rename', async () => {
  const db=backend(); db.projects.push({id:'p1',name:'Old',messages:[],specifications:[]},{id:'p2',name:'Remove'});
  const slow=deferred(); let delay=false;
  const api=(path,options)=>{
    if(options?.method==='PATCH') return Promise.resolve({id:'p1',name:options.body.name});
    if(options?.method==='DELETE') return Promise.resolve({id:'p2'});
    if(path==='/projects' && delay) return slow.promise;
    return db.api(path,options);
  };
  const store=new WorkspaceController({api});
  await store.loadProjects(); await store.selectProject('p1'); store.setText('Keep draft');
  delay=true; const loading=store.loadProjects();
  await store.renameProject('p1','Renamed'); await store.deleteProject('p2');
  slow.resolve([{id:'p1',name:'Old'},{id:'p2',name:'Remove'}]); await loading;
  assert.deepEqual(store.getSnapshot().projects.map(p=>[p.id,p.name]),[['p1','Renamed']]);
  assert.equal(store.getSnapshot().text,'Keep draft'); assert.equal(store.getSnapshot().projectId,'p1');
});

test('rename during a pending conversation read cannot restore the old title', async () => {
  const read=deferred();
  const api=(path,options)=>{
    if(path==='/projects') return Promise.resolve([{id:'p1',name:'Old'}]);
    if(options?.method==='PATCH') return Promise.resolve({id:'p1',name:'Renamed'});
    return read.promise;
  };
  const store=new WorkspaceController({api});
  await store.loadProjects();
  const loading=store.selectProject('p1');
  await store.renameProject('p1','Renamed');
  read.resolve({id:'p1',name:'Old',messages:[],specifications:[]});
  await loading;
  assert.equal(store.getSnapshot().project.name,'Renamed');
  assert.equal(store.getSnapshot().loadingProject,false);
});

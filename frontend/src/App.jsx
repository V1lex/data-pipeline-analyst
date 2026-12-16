import { useEffect, useRef, useState, useSyncExternalStore } from 'react';
import Navigation from './workspace-v4/sections/conversation-navigation/Navigation.jsx';
import Conversation from './workspace-v4/sections/conversation/Conversation.jsx';
import ContextDrawer from './workspace-v4/sections/context-drawer/ContextDrawer.jsx';
import ContextualArtifacts from './workspace-v4/sections/contextual-artifacts/ContextualArtifacts.jsx';
import { WorkspaceController, selectWorkspace } from './workspace-v4/state.js';
import { installGraphDragRecovery } from './workspace-v4/graph-drag-recovery.js';
import { SchemaPanel } from './workspace-v4/Inspector.jsx';
import WorkflowActions from './workspace-v4/WorkflowActions.jsx';
import AgentDebugPanel from './workspace-v4/AgentDebugPanel.jsx';
import { Icon } from './workspace-v4/icons.jsx';
import { AccountSettings, SignIn } from './workspace-v4/Account.jsx';
import { request, errorText } from './api/client.js';

// TEMPORARY: set to true to restore the agent JSON debug panel.
const SHOW_AGENT_DEBUG_PANEL = false;

function useMedia(query) {
  const [matches,setMatches] = useState(() => window.matchMedia(query).matches);
  useEffect(() => {
    const media = window.matchMedia(query);
    const update = () => setMatches(media.matches);
    media.addEventListener('change',update);
    return () => media.removeEventListener('change',update);
  },[query]);
  return matches;
}

function Workspace({ user, onUpdated, onLogout, onSignedOut }) {
  const [store] = useState(() => new WorkspaceController({ storage: window.localStorage }));
  const state = useSyncExternalStore(store.subscribe,store.getSnapshot);
  const view = selectWorkspace(state);
  const [drawer,setDrawer] = useState(null);
  const [navigationOpen,setNavigationOpen] = useState(false);
  const [accountOpen,setAccountOpen] = useState(false);
  const openerRef = useRef(null);
  const composerFocusRef = useRef(null);
  useEffect(() => { composerFocusRef.current = document.querySelector('.pa-conversation__composer textarea'); },[]);
  const narrowDrawer = useMedia('(max-width: 1100px)');
  const narrowNavigation = useMedia('(max-width: 900px)');
  const modal = Boolean((drawer && narrowDrawer) || (navigationOpen && narrowNavigation));

  useEffect(() => { void store.loadProjects({restore:true}); },[store]);
  useEffect(() => installGraphDragRecovery(window), []);
  useEffect(() => {
    if (!view.pending || !state.specId) return;
    const timer = setInterval(() => void store.refreshVerification(),1800);
    return () => clearInterval(timer);
  },[store,view.pending,state.specId]);

  function openDrawer(mode,event) {
    if (event?.currentTarget) openerRef.current = event.currentTarget;
    else if (!drawer && document.activeElement instanceof HTMLElement) openerRef.current = document.activeElement;
    setNavigationOpen(false);
    setDrawer(mode);
  }
  function selectProject(id) { setDrawer(null); setNavigationOpen(false); void store.selectProject(id); }
  function newConversation() { setDrawer(null); setNavigationOpen(false); store.newConversation(); }
  const inspectorProps = {state, view};
  return <div className={`pa-app${drawer ? ' pa-app--drawer-open' : ''}`}>
    <div className="pa-navigation-host" inert={drawer && narrowDrawer ? true : undefined} aria-hidden={drawer && narrowDrawer ? true : undefined}>
      <Navigation user={user} onAccount={() => { setNavigationOpen(false); setAccountOpen(true); }} projects={state.projects} projectId={state.projectId} busy={state.busy} open={navigationOpen} onSelect={selectProject} onNew={newConversation} onClose={() => setNavigationOpen(false)} onRename={(id,name) => store.renameProject(id,name)} onDelete={async id => { const selected = state.projectId === id; const deleted = await store.deleteProject(id); if (deleted && selected) setDrawer(null); return deleted; }}/>
    </div>
    <main className="pa-main" inert={modal ? true : undefined} aria-hidden={modal ? true : undefined}>
      <header className="pa-topbar">
        <button className="pa-icon-button pa-menu-button" onClick={() => { setDrawer(null); setNavigationOpen(true); }} aria-label="Открыть историю диалогов" aria-expanded={navigationOpen}><Icon name="menu"/></button>
        <div className="pa-conversation-title">{state.project?.name || (state.loadingProject ? 'Открываем диалог…' : '')}</div>
        {state.project && <div className="pa-header-actions">
          <button className={`pa-header-action${drawer === 'schema' ? ' is-active' : ''}`} onClick={event => openDrawer('schema',event)} aria-expanded={drawer === 'schema'}><Icon name="schema"/><span>Схема</span></button>
          {SHOW_AGENT_DEBUG_PANEL && state.debugPayload && <button className={`pa-header-action${drawer === 'agent-debug' ? ' is-active' : ''}`} onClick={event => openDrawer('agent-debug',event)} aria-expanded={drawer === 'agent-debug'} title="Временная панель отладки"><Icon name="code"/><span>JSON агента</span></button>}
        </div>}
      </header>
      <Conversation project={state.project} loading={state.loadingProject} text={state.text} busy={state.busy} pendingMessage={state.pendingMessage} error={drawer ? '' : state.error} attachments={state.attachments} onAttachFiles={files => store.attachFiles(files)} onRemoveAttachment={id => store.removeAttachment(id)} onTextChange={value => store.setText(value)} onSend={event => { event.preventDefault(); void store.send(); }} onDismissError={() => store.dismissError()}
        artifacts={<ContextualArtifacts spec={state.spec} generated={state.generated} processCode={view.snapshot.process_code}/>}
        actions={<WorkflowActions state={state} view={view} onApprove={() => void store.approveAndVerify()} onGenerate={() => void store.generateApprovedCode()} onEdit={() => document.querySelector('.pa-conversation__composer textarea')?.focus()}/> }/>
    </main>
    <ContextDrawer mode={drawer} title={drawer === 'agent-debug' ? 'JSON ответа агента' : 'Схема'} onClose={() => setDrawer(null)} openerRef={openerRef} fallbackFocusRef={composerFocusRef}>
      {state.error && <div className="pa-drawer-error" role="alert"><p>{state.error}</p><button type="button" className="pa-text-button" onClick={() => store.dismissError()}>Закрыть ошибку</button></div>}
      {state.busy && <p className="pa-inspector-muted" role="status">{state.busy}</p>}
      {drawer === 'schema' && <SchemaPanel {...inspectorProps}/> }
      {SHOW_AGENT_DEBUG_PANEL && drawer === 'agent-debug' && <AgentDebugPanel payload={state.debugPayload}/>}
    </ContextDrawer>
    {accountOpen && <AccountSettings user={user} onClose={() => setAccountOpen(false)} onUpdated={onUpdated} onLogout={onLogout} onSignedOut={onSignedOut}/>}
  </div>;
}

export default function App() {
  const [user, setUser] = useState(undefined);
  const [error, setError] = useState('');
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let active = true;
    request('/auth/me').then(result => { if (active) setUser(result); }).catch(failure => {
      if (!active) return;
      if (failure.status === 401) setUser(null);
      else setError(errorText(failure));
    });
    return () => { active = false; };
  }, [attempt]);
  if (error) return <main className="pa-account-screen"><section className="pa-account-card"><p role="alert">{error}</p><button className="pa-account-primary" onClick={() => { setError(''); setAttempt(value => value + 1); }}>Повторить</button></section></main>;
  if (user === undefined) return <main className="pa-account-screen" role="status">Проверяем вход…</main>;
  if (user === null) return <SignIn onSignedIn={setUser}/>;
  return <Workspace user={user} onUpdated={setUser} onLogout={() => request('/auth/logout', { method: 'POST' })} onSignedOut={() => setUser(null)}/>;
}

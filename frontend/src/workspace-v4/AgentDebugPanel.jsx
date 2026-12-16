import { useState } from 'react';
import { Icon } from './icons.jsx';

// TEMPORARY: remove this panel after formal_model debugging is complete.
export default function AgentDebugPanel({ payload }) {
  const [copyState, setCopyState] = useState('');
  const json = JSON.stringify(payload, null, 2);

  async function copyPayload() {
    try {
      await navigator.clipboard.writeText(json);
      setCopyState('Скопировано');
    } catch {
      setCopyState('Не удалось скопировать');
    }
  }

  if (!payload) return <p className="pa-inspector-muted">Для этого ответа нет отладочных данных.</p>;

  return (
    <section className="pa-agent-debug" aria-label="Отладочный ответ агента">
      <div className="pa-agent-debug__notice">
        Временная панель отладки. JSON включает ответы агента, ошибки валидации и сохранённые модели.
      </div>
      <div className="pa-agent-debug__toolbar">
        <span>{payload.attempts?.length || 0} ответ(а) агента</span>
        <button type="button" className="pa-button" onClick={copyPayload}>
          <Icon name="copy" size={16}/>
          {copyState || 'Копировать JSON'}
        </button>
      </div>
      <pre className="pa-agent-debug__json"><code>{json}</code></pre>
    </section>
  );
}

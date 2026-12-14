import { artifactUrl } from '../../../api/client.js';
import { useState } from 'react';
import { Icon } from '../../icons.jsx';
import './artifacts.css';

function CodeFile({ artifact }) {
  const [content, setContent] = useState(null);
  const [status, setStatus] = useState('');
  async function load() {
    if (content !== null) return content;
    const response = await fetch(artifactUrl(artifact.spec_id, artifact.id));
    if (!response.ok) throw new Error('Не удалось открыть файл.');
    const text = await response.text();
    setContent(text);
    return text;
  }
  async function open() {
    try { setStatus(''); await load(); } catch { setStatus('Не удалось открыть файл.'); }
  }
  async function copy() {
    try { await navigator.clipboard.writeText(await load()); setStatus('Код скопирован'); }
    catch { setStatus('Не удалось скопировать код.'); }
  }
  return <div className="pa-artifacts__code-card">
    <strong>{artifact.filename}</strong>
    <div className="pa-artifacts__code-actions"><button type="button" onClick={open}>Посмотреть</button><button type="button" onClick={copy}>Копировать код</button><a href={artifactUrl(artifact.spec_id, artifact.id)} download={artifact.filename}>Скачать .py</a></div>
    {status && <span role="status">{status}</span>}
    {content !== null && <pre>{content}</pre>}
  </div>;
}

function verificationLabel(run) {
  if (run.status === 'QUEUED') return 'Проверка в очереди';
  if (run.status === 'RUNNING') return 'Проверяем модель…';
  if (run.status === 'FINISHED') {
    if (run.result_json?.status === 'PROPERTY_HOLDS') return 'Модель проверена';
    if (run.result_json?.status === 'PROPERTY_VIOLATED') return 'Найдено нарушение';
  }
  return 'Результат проверки';
}

export default function ContextualArtifacts({
  spec,
  generated,
  onOpenSpecification,
  onOpenVerification,
}) {
  if (!spec?.id) return null;

  const artifacts = new Map();
  for (const artifact of spec.artifacts || []) {
    if (artifact.spec_id === spec.id && artifact.id && artifact.filename?.trim()) {
      artifacts.set(artifact.id, artifact);
    }
  }
  if (
    generated?.spec_id === spec.id &&
    generated.artifact_id &&
    generated.filename?.trim() &&
    !artifacts.has(generated.artifact_id)
  ) {
    artifacts.set(generated.artifact_id, {
      id: generated.artifact_id,
      spec_id: generated.spec_id,
      filename: generated.filename,
      answer: generated.answer,
    });
  }
  if (generated?.spec_id === spec.id && generated.artifact_id && artifacts.has(generated.artifact_id)) {
    artifacts.set(generated.artifact_id, { ...artifacts.get(generated.artifact_id), answer: generated.answer || artifacts.get(generated.artifact_id).answer, codeValidation: generated.code_validation });
  }

  const run = spec.verifications?.at(-1);
  const verified = run?.status === 'FINISHED' && run.result_json?.status === 'PROPERTY_HOLDS';

  return (
    <div className="pa-artifacts">
      <div className="pa-artifacts__actions" role="group" aria-label="Действия со спецификацией">
        <button type="button" className="pa-artifacts__action" onClick={onOpenSpecification}>
          <Icon name="schema" size={16} />
          <span>Спецификация</span>
        </button>
        {run && (
          <button type="button" className="pa-artifacts__action pa-artifacts__verification" onClick={onOpenVerification}>
            {verified && <Icon name="check" size={16} />}
            <span>{verificationLabel(run)}</span>
          </button>
        )}
      </div>
      {artifacts.size > 0 && (
        <ul className="pa-artifacts__files" aria-label="Файлы спецификации">
          {[...artifacts.values()].map(artifact => (
            <li className="pa-artifacts__item" key={artifact.id}>
              {artifact.answer && <div className="pa-artifacts__answer"><p>{artifact.answer}</p><small>Это описание сгенерированного кода; результат появится после его выполнения.</small></div>}
              {(artifact.codeValidation || artifact.code_validation) === 'llm_reviewed' && <p>Код проверен отдельным запросом к языковой модели. Проверка не гарантирует корректность и не заменяет тестирование.</p>}
              {(artifact.codeValidation || artifact.code_validation) === 'review_unavailable' && <p role="status">Не удалось проверить код независимой моделью. Код доступен как непроверенный черновик.</p>}
              <CodeFile artifact={artifact}/>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

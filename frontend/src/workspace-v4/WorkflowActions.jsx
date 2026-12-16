import { useEffect, useState } from 'react';
import { request } from '../api/client.js';

const proposals = new Map();

export default function WorkflowActions({ state, view, onApprove, onGenerate, onEdit }) {
  const process = view.snapshot.process_graph;
  const hasQuestions = Boolean(view.snapshot.last_response?.clarification_questions?.length);
  const verification = process ? view.snapshot.process_verification : view.verdict;
  const verified = process ? !hasQuestions && view.snapshot.process_approved && verification?.status === 'PROPERTY_HOLDS' : view.verified;
  const failed = verification && !['PROPERTY_HOLDS', 'QUEUED', 'RUNNING'].includes(verification.status);
  const [feedback, setFeedback] = useState('');
  useEffect(() => {
    let active = true;
    setFeedback('');
    if (!process && state.specId && view.run?.id && ['PROPERTY_VIOLATED', 'PROPERTY_UNREACHABLE'].includes(verification?.status)) {
      const key = `${state.specId}:${view.run.id}`;
      if (!proposals.has(key)) {
        const task = request(`/specifications/${state.specId}/verifications/${view.run.id}/proposals`, { method: 'POST' });
        proposals.set(key, task);
        task.catch(() => proposals.delete(key));
      }
      proposals.get(key).then(result => { if (active) setFeedback(result?.proposal?.proposed_change || 'Уточните переходы и опишите исправления в чате.'); })
        .catch(() => { if (active) setFeedback('Не удалось подготовить предложение. Уточните переходы и опишите исправления в чате.'); });
    }
    return () => { active = false; };
  }, [process, state.specId, view.run?.id, verification?.status]);
  const draft = process ? !view.snapshot.process_approved && !hasQuestions : !state.specId && view.canBuild && view.pipeline;
  const hasCode = process ? !!view.snapshot.process_code : !!state.generated || (state.spec?.artifacts || []).some(item => item.filename?.endsWith('.py'));
  if (!draft && !verified && !failed) return null;
  return <div className="pa-workflow" aria-label="Согласование схемы">
    {draft && <><p>Проверьте схему. Всё верно?</p><div className="pa-inspector-actions"><button className="pa-button pa-button--primary" disabled={!!state.busy} onClick={onApprove}>Да, я согласен</button><button className="pa-button" disabled={!!state.busy} onClick={onEdit}>Нет, хочу внести правки</button></div></>}
    {verified && <>{!process && !hasCode && <p>Проверка TLC завершилась успешно. Она проверяет модель переходов, а не корректность данных и кода.</p>}{!hasCode && <button className="pa-button pa-button--primary" disabled={!!state.busy} onClick={onGenerate}>Получить код</button>}</>}
    {failed && <><p>{['PROPERTY_VIOLATED', 'PROPERTY_UNREACHABLE', 'MODEL_INVALID'].includes(verification.status) ? 'Проверка обнаружила проблему в модели. Опишите необходимые правки в чате.' : 'Проверку не удалось завершить. Попробуйте ещё раз.'}</p>{feedback && <p>{feedback}</p>}<button className="pa-button" disabled={!!state.busy} onClick={process ? onApprove : onEdit}>{process ? 'Повторить проверку' : 'Внести правки'}</button></>}
  </div>;
}

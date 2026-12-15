import { artifactUrl } from '../../../api/client.js';
import { Icon } from '../../icons.jsx';
import './artifacts.css';

export default function ContextualArtifacts({ spec, generated, processCode }) {
  const artifact = generated && spec?.id && generated.spec_id === spec.id ? { id: generated.artifact_id, spec_id: spec.id, filename: generated.filename, validation: generated.code_validation } : (spec?.artifacts || []).filter(item => item.filename?.endsWith('.py')).at(-1);
  const code = processCode || null;
  if (!code && !artifact) return null;
  const filename = code?.filename || artifact.filename;
  function download() {
    const url = URL.createObjectURL(new Blob([code.content], { type: 'text/x-python' }));
    const link = document.createElement('a'); link.href = url; link.download = filename; link.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  const validation = code?.code_validation || artifact?.validation || artifact?.code_validation;
  return <div className="pa-artifacts">
    {validation === 'review_unavailable' && <p role="status">Проверка кода второй моделью недоступна. Файл содержит непроверенный черновик.</p>}
    {code ? <button className="pa-artifacts__file" type="button" onClick={download} aria-label={`Скачать ${filename}`}><Icon name="code" size={20}/><span className="pa-artifacts__filename">{filename}</span><Icon name="download" size={20}/></button> : <a className="pa-artifacts__file" href={artifactUrl(artifact.spec_id, artifact.id)} download={filename} aria-label={`Скачать ${filename}`}><Icon name="code" size={20}/><span className="pa-artifacts__filename">{filename}</span><Icon name="download" size={20}/></a>}
  </div>;
}

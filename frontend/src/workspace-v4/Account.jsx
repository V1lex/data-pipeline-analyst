import { useEffect, useRef, useState } from 'react';
import { request, errorText } from '../api/client.js';
import { Icon } from './icons.jsx';
import './account.css';

const unavailable = 'Восстановление и смена пароля пока недоступны. Попробуйте вспомнить пароль или создайте новый аккаунт.';

export function SignIn({ onSignedIn }) {
  const [register, setRegister] = useState(false);
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState(false);

  async function submit(event) {
    event.preventDefault();
    setError(''); setNotice(''); setBusy(true);
    try {
      const body = register ? { name, email, password } : { email, password };
      onSignedIn(await request(register ? '/auth/register' : '/auth/login', { method: 'POST', body }));
    } catch (failure) { setError(errorText(failure)); }
    finally { setBusy(false); }
  }
  function switchMode() { setRegister(!register); setError(''); setNotice(''); setPassword(''); }

  return <main className="pa-account-screen">
    <div className="pa-account-brand"><Icon name="wave" size={29}/><span>Pipeline</span></div>
    <section className="pa-account-card">
      <h1>{register ? 'Создать аккаунт' : 'Войти в аккаунт'}</h1>
      <p className="pa-account-intro">{register ? 'Создайте аккаунт, чтобы сохранять свои диалоги.' : 'Войдите, чтобы продолжить работу с диалогами.'}</p>
      <form className="pa-account-form" onSubmit={submit}>
        {register && <label>Отображаемое имя<input autoComplete="name" value={name} onChange={e => setName(e.target.value)} required maxLength={80}/></label>}
        <label>Электронная почта<input type="email" autoComplete="email" value={email} onChange={e => setEmail(e.target.value)} required maxLength={254}/></label>
        <label>Пароль<input type="password" autoComplete={register ? 'new-password' : 'current-password'} value={password} onChange={e => setPassword(e.target.value)} required maxLength={128} minLength={register ? 12 : undefined}/></label>
        {register && <><p className="pa-account-hint">Не менее 12 символов: хотя бы одна буква и одна цифра.</p><p className="pa-account-warning">Запишите пароль в надёжное место: восстановление пока недоступно.</p></>}
        {error && <p className="pa-account-error" role="alert">{error}</p>}
        {notice && <p className="pa-account-notice" role="status">{notice}</p>}
        <button className="pa-account-primary" disabled={busy} type="submit">{busy ? 'Подождите…' : register ? 'Зарегистрироваться' : 'Войти'}</button>
      </form>
      {!register && <button className="pa-account-link" type="button" onClick={() => setNotice(unavailable)}>Забыли пароль?</button>}
      <button className="pa-account-link" type="button" onClick={switchMode}>{register ? 'Уже есть аккаунт? Войти' : 'Нет аккаунта? Зарегистрироваться'}</button>
    </section>
  </main>;
}

export function AccountSettings({ user, onClose, onUpdated, onLogout }) {
  const [name, setName] = useState(user.name);
  const [notice, setNotice] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const ref = useRef(null);
  useEffect(() => { ref.current?.showModal(); }, []);
  async function save(event) {
    event.preventDefault(); setError(''); setNotice(''); setBusy(true);
    try { onUpdated(await request('/auth/me', { method: 'PATCH', body: { name } })); setNotice('Имя сохранено.'); }
    catch (failure) { setError(errorText(failure)); }
    finally { setBusy(false); }
  }
  return <dialog ref={ref} className="pa-account-dialog" aria-labelledby="account-title" onClose={onClose}>
    <div className="pa-account-dialog__header"><h2 id="account-title">Настройки аккаунта</h2><button type="button" aria-label="Закрыть" onClick={() => ref.current?.close()}><Icon name="close" size={20}/></button></div>
    <div className="pa-account-identity"><span className="pa-account-avatar">{(Array.from(user.name.trim())[0] || '?').toLocaleUpperCase()}</span><div><strong>{user.name}</strong><p>{user.email}</p></div></div>
    <form className="pa-account-form" onSubmit={save}>
      <label>Отображаемое имя<input value={name} onChange={e => setName(e.target.value)} maxLength={80} required/></label>
      <button className="pa-account-primary" type="submit" disabled={busy || !name.trim() || name.trim() === user.name}>Сохранить имя</button>
    </form>
    <button className="pa-account-setting" type="button" onClick={() => { setError(''); setNotice(unavailable); }}>Изменить пароль</button>
    {notice && <p className="pa-account-notice" role="status">{notice}</p>}
    {error && <p className="pa-account-error" role="alert">{error}</p>}
    <button className="pa-account-setting pa-account-logout" type="button" onClick={async () => { try { await onLogout(); } catch (failure) { setError(errorText(failure)); } }}>Выйти из аккаунта</button>
  </dialog>;
}

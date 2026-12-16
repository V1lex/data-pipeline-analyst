import { useEffect, useRef, useState } from 'react';
import { request, errorText } from '../api/client.js';
import { Icon } from './icons.jsx';
import './account.css';

const unavailable = 'Восстановление пароля пока недоступно. Если пароль забыт, создайте новый аккаунт.';

function useAnimatedDialog(onClose) {
  const ref = useRef(null);
  const [closing, setClosing] = useState(false);
  useEffect(() => {
    if (!ref.current?.open) ref.current?.showModal();
  }, []);
  useEffect(() => {
    if (!closing) return undefined;
    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    const timer = window.setTimeout(() => ref.current?.close(), reduced ? 0 : 160);
    return () => window.clearTimeout(timer);
  }, [closing]);
  return { ref, closing, close: () => setClosing(true), onClose };
}

function NoticeDialog({ onClose, title }) {
  const dialog = useAnimatedDialog(onClose);
  return <dialog ref={dialog.ref} className={`pa-account-dialog pa-account-notice-dialog${dialog.closing ? ' is-closing' : ''}`}
    aria-labelledby="password-notice-title" onClose={event => { event.stopPropagation(); onClose(); }} onCancel={event => { event.preventDefault(); event.stopPropagation(); dialog.close(); }}>
    <div className="pa-account-dialog__header"><h2 id="password-notice-title">{title}</h2><button type="button" aria-label="Закрыть" onClick={dialog.close}><Icon name="close" size={20}/></button></div>
    <p className="pa-account-notice-copy">{unavailable}</p>
    <div className="pa-account-dialog__actions"><button className="pa-account-primary" type="button" onClick={dialog.close} autoFocus>Понятно</button></div>
  </dialog>;
}

export function SignIn({ onSignedIn }) {
  const [register, setRegister] = useState(false);
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState(false);
  const [busy, setBusy] = useState(false);
  const [leaving, setLeaving] = useState(false);
  const [switching, setSwitching] = useState(false);
  const authDialog = useRef(null);
  const switchTimer = useRef(null);
  useEffect(() => { if (!authDialog.current?.open) authDialog.current?.showModal(); }, []);
  useEffect(() => () => window.clearTimeout(switchTimer.current), []);

  async function submit(event) {
    event.preventDefault();
    setError(''); setNotice(false); setBusy(true);
    try {
      const body = register ? { name, email, password } : { email, password };
      const user = await request(register ? '/auth/register' : '/auth/login', { method: 'POST', body });
      setLeaving(true);
      const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      await new Promise(resolve => window.setTimeout(resolve, reduced ? 0 : 160));
      onSignedIn(user);
    } catch (failure) { setError(errorText(failure)); }
    finally { setBusy(false); }
  }
  function switchMode() {
    if (busy || switching) return;
    setSwitching(true);
    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    switchTimer.current = window.setTimeout(() => {
      setRegister(value => !value); setError(''); setNotice(false); setPassword(''); setShowPassword(false); setSwitching(false);
    }, reduced ? 0 : 140);
  }

  return <main className="pa-account-screen">
    <div className="pa-account-brand"><span>Pipeline</span></div>
    <dialog ref={authDialog} className={`pa-account-dialog pa-auth-dialog${leaving ? ' is-closing' : ''}`} aria-labelledby="auth-title" onCancel={event => event.preventDefault()}>
    <section key={register ? 'register' : 'login'} className={`pa-auth-view${switching ? ' is-switching' : ''}`}>
      <h1 id="auth-title">{register ? 'Создать аккаунт' : 'Войти в аккаунт'}</h1>
      <p className="pa-account-intro">{register ? 'Создайте аккаунт, чтобы сохранять свои диалоги.' : 'Войдите, чтобы продолжить работу с диалогами.'}</p>
      <form className="pa-account-form" onSubmit={submit}>
        {register && <label>Отображаемое имя<input autoComplete="name" value={name} onChange={e => setName(e.target.value)} required maxLength={80}/></label>}
        <label>Электронная почта<input type="email" autoComplete="email" value={email} onChange={e => setEmail(e.target.value)} required maxLength={254}/></label>
        <label>Пароль<span className="pa-account-password"><input type={showPassword ? 'text' : 'password'} autoComplete={register ? 'new-password' : 'current-password'} value={password} onChange={e => setPassword(e.target.value)} required maxLength={128} minLength={register ? 12 : undefined}/><button type="button" className="pa-account-password__toggle" aria-label={showPassword ? 'Скрыть пароль' : 'Показать пароль'} aria-pressed={showPassword} onClick={() => setShowPassword(value => !value)}><Icon name={showPassword ? 'eye-off' : 'eye'} size={20}/></button></span></label>
        {register && <><p className="pa-account-hint">Не менее 12 символов: хотя бы одна буква и одна цифра.</p><p className="pa-account-warning">Запишите пароль в надёжное место: восстановление пока недоступно.</p></>}
        {error && <p className="pa-account-error" role="alert">{error}</p>}
        <button className="pa-account-primary" disabled={busy} type="submit">{busy ? 'Подождите…' : register ? 'Зарегистрироваться' : 'Войти'}</button>
      </form>
      <div className="pa-account-links">
        {!register && <button className="pa-account-link" type="button" onClick={() => setNotice(true)}>Забыли пароль?</button>}
        <button className="pa-account-link" type="button" onClick={switchMode}>{register ? 'Уже есть аккаунт? Войти' : 'Нет аккаунта? Зарегистрироваться'}</button>
      </div>
    </section>
    {notice && <NoticeDialog title="Восстановление пароля недоступно" onClose={() => setNotice(false)}/>}
    </dialog>
  </main>;
}

export function AccountSettings({ user, onClose, onUpdated, onLogout, onSignedOut }) {
  const [name, setName] = useState(user.name);
  const [panel, setPanel] = useState(null);
  const [currentPassword, setCurrentPassword] = useState('');
  const [newEmail, setNewEmail] = useState(user.email);
  const [newPassword, setNewPassword] = useState('');
  const [notice, setNotice] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const dialog = useAnimatedDialog(onClose);
  function openPanel(next) {
    setPanel(panel === next ? null : next);
    setCurrentPassword(''); setNewPassword(''); setNewEmail(user.email); setError(''); setNotice('');
  }
  async function save(event) {
    event.preventDefault(); setError(''); setNotice(''); setBusy(true);
    try { onUpdated(await request('/auth/me', { method: 'PATCH', body: { name } })); setNotice('Имя сохранено.'); }
    catch (failure) { setError(errorText(failure)); }
    finally { setBusy(false); }
  }
  async function saveEmail(event) {
    event.preventDefault(); setError(''); setNotice(''); setBusy(true);
    try {
      onUpdated(await request('/auth/email', { method: 'PATCH', body: { email: newEmail, current_password: currentPassword } }));
      setPanel(null); setCurrentPassword(''); setNotice('Почта сохранена.');
    } catch (failure) { setError(errorText(failure)); }
    finally { setBusy(false); }
  }
  async function savePassword(event) {
    event.preventDefault(); setError(''); setNotice(''); setBusy(true);
    try {
      await request('/auth/password', { method: 'PATCH', body: { current_password: currentPassword, new_password: newPassword } });
      setPanel(null); setCurrentPassword(''); setNewPassword('');
      setNotice('Пароль изменён. Остальные сессии завершены.');
    } catch (failure) { setError(errorText(failure)); }
    finally { setBusy(false); }
  }
  return <dialog ref={dialog.ref} className={`pa-account-dialog${dialog.closing ? ' is-closing' : ''}`} aria-labelledby="account-title" onClose={onClose} onCancel={event => { event.preventDefault(); event.stopPropagation(); dialog.close(); }}>
    <div className="pa-account-dialog__header"><h2 id="account-title">Настройки аккаунта</h2><button type="button" aria-label="Закрыть" onClick={dialog.close}><Icon name="close" size={20}/></button></div>
    <div className="pa-account-identity"><span className="pa-account-avatar">{(Array.from(user.name.trim())[0] || '?').toLocaleUpperCase()}</span><div><strong>{user.name}</strong><p>{user.email}</p></div></div>
    <form className="pa-account-form" onSubmit={save}>
      <label>Отображаемое имя<input value={name} onChange={e => setName(e.target.value)} maxLength={80} required/></label>
      <button className="pa-account-primary" type="submit" disabled={busy || !name.trim() || name.trim() === user.name}>Сохранить имя</button>
    </form>
    <button className="pa-account-setting" type="button" aria-expanded={panel === 'email'} onClick={() => openPanel('email')}>Изменить почту <span aria-hidden="true">›</span></button>
    {panel === 'email' && <form className="pa-account-form pa-account-inline-form" onSubmit={saveEmail}>
      <label>Новая почта<input type="email" autoComplete="email" value={newEmail} onChange={e => setNewEmail(e.target.value)} required maxLength={254}/></label>
      <label>Текущий пароль<input type="password" autoComplete="current-password" value={currentPassword} onChange={e => setCurrentPassword(e.target.value)} required maxLength={128}/></label>
      <button className="pa-account-primary" type="submit" disabled={busy || !newEmail.trim() || newEmail.trim().toLowerCase() === user.email}>{busy ? 'Сохраняем…' : 'Сохранить почту'}</button>
    </form>}
    <button className="pa-account-setting" type="button" aria-expanded={panel === 'password'} onClick={() => openPanel('password')}>Изменить пароль <span aria-hidden="true">›</span></button>
    {panel === 'password' && <form className="pa-account-form pa-account-inline-form" onSubmit={savePassword}>
      <label>Текущий пароль<input type="password" autoComplete="current-password" value={currentPassword} onChange={e => setCurrentPassword(e.target.value)} required maxLength={128}/></label>
      <label>Новый пароль<input type="password" autoComplete="new-password" value={newPassword} onChange={e => setNewPassword(e.target.value)} required minLength={12} maxLength={128}/></label>
      <p className="pa-account-hint">Не менее 12 символов: хотя бы одна буква и одна цифра.</p>
      <button className="pa-account-primary" type="submit" disabled={busy || newPassword.length < 12}>{busy ? 'Сохраняем…' : 'Изменить пароль'}</button>
    </form>}
    {notice && <p className="pa-account-notice" role="status">{notice}</p>}
    {error && <p className="pa-account-error" role="alert">{error}</p>}
    <button className="pa-account-setting pa-account-logout" type="button" onClick={async () => {
      try {
        await onLogout();
        dialog.close();
        const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
        window.setTimeout(onSignedOut, reduced ? 0 : 160);
      } catch (failure) { setError(errorText(failure)); }
    }}>Выйти из аккаунта</button>
  </dialog>;
}

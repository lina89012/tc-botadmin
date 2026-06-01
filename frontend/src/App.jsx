import React, { useEffect, useState } from 'react';
import { login, getToken, clearToken, api } from './api.js';

const tabStyle = (active) => ({
  padding: '8px 16px',
  cursor: 'pointer',
  borderBottom: active ? '2px solid #2787f5' : '2px solid transparent',
  fontWeight: active ? 600 : 400,
});

export default function App() {
  const [authed, setAuthed] = useState(!!getToken());
  const [tab, setTab] = useState('contracts');

  if (!authed) return <Login onSuccess={() => setAuthed(true)} />;

  return (
    <div style={{ fontFamily: 'system-ui, sans-serif', padding: 16, maxWidth: 1000, margin: '0 auto' }}>
      <header style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <h2 style={{ margin: 0 }}>АРМ администратора</h2>
        <button onClick={() => { clearToken(); setAuthed(false); }}>Выйти</button>
      </header>

      <nav style={{ display: 'flex', gap: 8, margin: '16px 0', borderBottom: '1px solid #eee', flexWrap: 'wrap' }}>
        <div style={tabStyle(tab === 'contracts')} onClick={() => setTab('contracts')}>Договоры</div>
        <div style={tabStyle(tab === 'impex')}     onClick={() => setTab('impex')}>Ввоз/Вывоз</div>
        <div style={tabStyle(tab === 'work')}      onClick={() => setTab('work')}>Работы</div>
        <div style={tabStyle(tab === 'pass')}      onClick={() => setTab('pass')}>Пропуска</div>
        <div style={tabStyle(tab === 'messages')}  onClick={() => setTab('messages')}>Сообщения</div>
      </nav>

      {tab === 'contracts' && <ContractsTab />}
      {tab === 'impex'     && <List loader={api.listImpEx}     columns={['id', 'direction', 'car_info', 'planned_date', 'responsible_name', 'cargo', 'status']} />}
      {tab === 'work'      && <List loader={api.listWork}      columns={['id', 'work_type', 'description', 'preferred_date', 'status']} />}
      {tab === 'pass'      && <PassList />}
      {tab === 'messages'  && <MessagesList />}
    </div>
  );
}

function Login({ onSuccess }) {
  const [u, setU] = useState('admin');
  const [p, setP] = useState('admin123');
  const [err, setErr] = useState(null);
  async function submit(e) {
    e.preventDefault();
    setErr(null);
    try { await login(u, p); onSuccess(); }
    catch (e) { setErr(e.message); }
  }
  return (
    <form onSubmit={submit} style={{ maxWidth: 320, margin: '40px auto', fontFamily: 'system-ui' }}>
      <h2>Вход в АРМ</h2>
      <div><input value={u} onChange={(e) => setU(e.target.value)} placeholder="Логин" style={{ width: '100%', padding: 8, margin: '4px 0' }} /></div>
      <div><input value={p} onChange={(e) => setP(e.target.value)} placeholder="Пароль" type="password" style={{ width: '100%', padding: 8, margin: '4px 0' }} /></div>
      <button type="submit" style={{ padding: '8px 16px' }}>Войти</button>
      {err && <p style={{ color: 'red' }}>{err}</p>}
    </form>
  );
}

function List({ loader, columns }) {
  const [rows, setRows] = useState(null);
  const [err, setErr] = useState(null);
  useEffect(() => {
    setRows(null); setErr(null);
    loader().then(setRows).catch((e) => setErr(e.message));
  }, [loader]);
  if (err) return <p style={{ color: 'red' }}>Ошибка: {err}</p>;
  if (!rows) return <p>Загрузка…</p>;
  if (rows.length === 0) return <p>Пусто.</p>;
  return (
    <table style={{ borderCollapse: 'collapse', width: '100%' }}>
      <thead><tr>{columns.map((c) => <th key={c} style={{ textAlign: 'left', padding: 6, borderBottom: '1px solid #ddd' }}>{c}</th>)}</tr></thead>
      <tbody>
        {rows.map((r) => (
          <tr key={r.id}>{columns.map((c) => <td key={c} style={{ padding: 6, borderBottom: '1px solid #f3f3f3' }}>{String(r[c] ?? '')}</td>)}</tr>
        ))}
      </tbody>
    </table>
  );
}

// Пропуска — отдельный вид с раскрытием текста заявления
function PassList() {
  const [rows, setRows] = useState(null);
  const [err, setErr] = useState(null);
  const [opened, setOpened] = useState(null);
  useEffect(() => {
    api.listPass().then(setRows).catch((e) => setErr(e.message));
  }, []);
  if (err) return <p style={{ color: 'red' }}>Ошибка: {err}</p>;
  if (!rows) return <p>Загрузка…</p>;
  if (rows.length === 0) return <p>Пусто.</p>;
  return (
    <div>
      {rows.map((r) => (
        <div key={r.id} style={{ border: '1px solid #eee', borderRadius: 8, padding: 12, marginBottom: 8 }}>
          <div style={{ display: 'flex', justifyContent: 'space-between' }}>
            <div>
              <b>№{r.id}</b> · {r.applicant_name} · ТТ {r.outlet || '—'}
              <div style={{ color: '#666', fontSize: 13 }}>
                Сотрудник: {r.employee_full_name}, тел. {r.employee_phone}
              </div>
            </div>
            <button onClick={() => setOpened(opened === r.id ? null : r.id)}>
              {opened === r.id ? 'Скрыть' : 'Показать заявление'}
            </button>
          </div>
          {opened === r.id && (
            <pre style={{ whiteSpace: 'pre-wrap', marginTop: 8, background: '#fafafa', padding: 8 }}>
              {r.rendered_text}
            </pre>
          )}
        </div>
      ))}
    </div>
  );
}

// Договоры — список + форма создания + inline-редактирование + деактивация
function ContractsTab() {
  const [rows, setRows] = useState(null);
  const [err, setErr] = useState(null);
  const [creating, setCreating] = useState(false);
  const [editingId, setEditingId] = useState(null);
  const [draft, setDraft] = useState({ number: '', tenant_name: '', outlet: '', phone: '' });

  const reload = () => { setErr(null); api.listContracts().then(setRows).catch((e) => setErr(e.message)); };
  useEffect(() => { reload(); }, []);

  function startCreate() {
    setDraft({ number: '', tenant_name: '', outlet: '', phone: '' });
    setEditingId(null);
    setCreating(true);
  }
  function startEdit(row) {
    setDraft({
      number: row.number, tenant_name: row.tenant_name,
      outlet: row.outlet || '', phone: row.phone || '',
    });
    setEditingId(row.id);
    setCreating(false);
  }
  function cancelForm() { setCreating(false); setEditingId(null); setErr(null); }

  async function save() {
    setErr(null);
    if (!draft.number.trim() || !draft.tenant_name.trim()) {
      setErr('Заполните номер договора и арендатора'); return;
    }
    try {
      if (creating) await api.createContract(draft);
      else          await api.updateContract(editingId, draft);
      cancelForm();
      reload();
    } catch (e) { setErr(e.message); }
  }

  async function toggleActive(row) {
    try { await api.updateContract(row.id, { is_active: !row.is_active }); reload(); }
    catch (e) { setErr(e.message); }
  }

  if (err && !rows) return <p style={{ color: 'red' }}>Ошибка: {err}</p>;
  if (!rows) return <p>Загрузка…</p>;

  return (
    <div>
      <div style={{ marginBottom: 12 }}>
        {!creating && editingId === null && (
          <button onClick={startCreate} style={{ padding: '8px 16px', background: '#2787f5', color: '#fff', border: 0, borderRadius: 6, cursor: 'pointer' }}>
            + Создать договор
          </button>
        )}
      </div>

      {(creating || editingId !== null) && (
        <div style={{ border: '1px solid #2787f5', borderRadius: 8, padding: 16, marginBottom: 16, background: '#f5faff' }}>
          <h3 style={{ marginTop: 0 }}>{creating ? 'Новый договор' : `Редактирование договора №${editingId}`}</h3>
          <FormRow label="Номер договора *">
            <input value={draft.number} onChange={(e) => setDraft({ ...draft, number: e.target.value })} placeholder="A-003/2025" style={inputSt} />
          </FormRow>
          <FormRow label="Арендатор (ФИО / организация) *">
            <input value={draft.tenant_name} onChange={(e) => setDraft({ ...draft, tenant_name: e.target.value })} placeholder='ИП Сидоров / ООО "Ромашка"' style={inputSt} />
          </FormRow>
          <FormRow label="Торговая точка">
            <input value={draft.outlet} onChange={(e) => setDraft({ ...draft, outlet: e.target.value })} placeholder="ТТ № 7, павильон 3" style={inputSt} />
          </FormRow>
          <FormRow label="Телефон">
            <input value={draft.phone} onChange={(e) => setDraft({ ...draft, phone: e.target.value })} placeholder="+7 900 000-00-00" style={inputSt} />
          </FormRow>
          {err && <p style={{ color: 'red' }}>{err}</p>}
          <div style={{ display: 'flex', gap: 8 }}>
            <button onClick={save} style={{ padding: '8px 16px', background: '#2787f5', color: '#fff', border: 0, borderRadius: 6 }}>
              {creating ? 'Создать' : 'Сохранить'}
            </button>
            <button onClick={cancelForm} style={{ padding: '8px 16px' }}>Отмена</button>
          </div>
        </div>
      )}

      {rows.length === 0
        ? <p>Договоров пока нет. Создайте первый.</p>
        : (
          <table style={{ borderCollapse: 'collapse', width: '100%' }}>
            <thead>
              <tr>
                {['ID','№ договора','Арендатор','ТТ','Телефон','Статус','Действия'].map((c) =>
                  <th key={c} style={{ textAlign: 'left', padding: 6, borderBottom: '1px solid #ddd' }}>{c}</th>)}
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id} style={{ opacity: r.is_active ? 1 : 0.5 }}>
                  <td style={tdSt}>{r.id}</td>
                  <td style={{ ...tdSt, fontFamily: 'monospace' }}>{r.number}</td>
                  <td style={tdSt}>{r.tenant_name}</td>
                  <td style={tdSt}>{r.outlet || '—'}</td>
                  <td style={tdSt}>{r.phone || '—'}</td>
                  <td style={tdSt}>{r.is_active ? <span style={{ color: 'green' }}>● активен</span> : <span style={{ color: '#999' }}>○ деактивирован</span>}</td>
                  <td style={tdSt}>
                    <button onClick={() => startEdit(r)} style={{ marginRight: 4 }}>Изменить</button>
                    <button onClick={() => toggleActive(r)}>{r.is_active ? 'Деактивировать' : 'Активировать'}</button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )
      }
    </div>
  );
}

const inputSt = { width: '100%', padding: 8, margin: '4px 0', boxSizing: 'border-box' };
const tdSt = { padding: 6, borderBottom: '1px solid #f3f3f3' };

function FormRow({ label, children }) {
  return (
    <div style={{ marginBottom: 8 }}>
      <label style={{ fontSize: 13, color: '#555', display: 'block', marginBottom: 2 }}>{label}</label>
      {children}
    </div>
  );
}

function MessagesList() {
  const [rows, setRows] = useState(null);
  const [err, setErr] = useState(null);
  const reload = () => api.listMessages().then(setRows).catch((e) => setErr(e.message));
  useEffect(() => { reload(); }, []);
  if (err) return <p style={{ color: 'red' }}>Ошибка: {err}</p>;
  if (!rows) return <p>Загрузка…</p>;
  if (rows.length === 0) return <p>Сообщений нет.</p>;
  return (
    <div>
      {rows.map((m) => (
        <div key={m.id} style={{
          border: '1px solid #eee', borderRadius: 8, padding: 12, marginBottom: 8,
          background: m.is_handled ? '#f6fff6' : '#fff',
        }}>
          <div style={{ display: 'flex', justifyContent: 'space-between' }}>
            <div>
              <b>№{m.id}</b> · tenant_id={m.tenant_id} · {new Date(m.created_at).toLocaleString()}
              {m.is_handled && <span style={{ color: 'green', marginLeft: 8 }}>✓ обработано</span>}
            </div>
            {!m.is_handled && (
              <button onClick={() => api.markHandled(m.id).then(reload)}>Пометить обработанным</button>
            )}
          </div>
          <pre style={{ whiteSpace: 'pre-wrap', marginTop: 6 }}>{m.text}</pre>
        </div>
      ))}
    </div>
  );
}

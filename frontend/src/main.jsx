import React, {useEffect, useState} from "react";
import {createRoot} from "react-dom/client";
import {request} from "./api";
import "./styles.css";

function Icon({name, size=18}) {
  const paths={
    inbox:<><path d="M4 4h16l2 11v5H2v-5L4 4Z"/><path d="M2 15h6l2 3h4l2-3h6"/></>,
    note:<><path d="M6 3h9l4 4v14H6z"/><path d="M14 3v5h5M9 12h7M9 16h5"/></>,
    link:<><path d="M10 13a4 4 0 0 0 6 0l3-3a4 4 0 0 0-6-6l-2 2"/><path d="M14 11a4 4 0 0 0-6 0l-3 3a4 4 0 0 0 6 6l2-2"/></>,
    plus:<><path d="M12 5v14M5 12h14"/></>,
    send:<><path d="m3 11 18-8-8 18-2-8-8-2ZM11 13l10-10"/></>,
    sparkle:<><path d="m12 3 2.1 6.9L21 12l-6.9 2.1L12 21l-2.1-6.9L3 12l6.9-2.1L12 3Z"/></>,
    external:<><path d="M13 5h6v6m0-6-9 9"/><path d="M19 13v6H5V5h6"/></>,
    refresh:<><path d="M20 10a8 8 0 0 0-14-4L3 9m0-6v6h6M4 14a8 8 0 0 0 14 4l3-3m0 6v-6h-6"/></>,
    check:<path d="m5 12 4 4 10-10"/>,
    trash:<><path d="M3 6h18M8 6V4h8v2M5 6l1 14h12l1-14M10 10v6m4-6v6"/></>,
    search:<><circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 5 5"/></>,
    copy:<><rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2"/></>,
    layers:<><path d="m12 3 9 5-9 5-9-5 9-5ZM3 12l9 5 9-5M3 16l9 5 9-5"/></>,
    clock:<><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></>,
    chevron:<path d="m6 9 6 6 6-6"/>,
    close:<path d="m6 6 12 12M18 6 6 18"/>,
    warning:<><path d="M12 3 2 21h20L12 3Zm0 6v5m0 3v1"/></>,
  };
  return <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{paths[name]}</svg>;
}

function Status({status}) {
  return <span className={"status "+status}><span className="status-dot"/>{status}</span>;
}
function SafeLink({url, children}) {
  if (!url || !/^https?:\/\//i.test(url)) return null;
  return <a href={url} target="_blank" rel="noreferrer noopener">{children} <Icon name="external" size={13}/></a>;
}
function formatDate(value) {
  try { return new Intl.DateTimeFormat(undefined,{month:"short",day:"numeric",hour:"numeric",minute:"2-digit"}).format(new Date(value)); }
  catch { return value; }
}
// Poll without overlapping requests; stop when the next delay is null.
function startPolling(path, onSuccess, onError) {
  let active = true, running = false, timer, controller;
  async function refresh() {
    if (!active || running) return;
    clearTimeout(timer);
    running = true;
    controller = new AbortController();
    let delay = null;
    try {
      const data = await request(path, undefined, controller.signal);
      if (active) delay = onSuccess(data);
    } catch (err) {
      if (active) {
        onError(err.message);
        delay = 10000;
      }
    } finally {
      running = false;
      if (active && delay !== null) timer = setTimeout(refresh, delay);
    }
  }
  function onVisible() {
    if (!document.hidden) refresh();
  }
  document.addEventListener("visibilitychange", onVisible);
  refresh();
  return () => {
    active = false;
    clearTimeout(timer);
    controller?.abort();
    document.removeEventListener("visibilitychange", onVisible);
  };
}

function App() {
  const [items,setItems]=useState([]);
  const [health,setHealth]=useState(null);
  const [healthError,setHealthError]=useState("");
  const [itemsError,setItemsError]=useState("");
  const [itemsRevision,setItemsRevision]=useState(0);
  const connectionError=healthError||itemsError;
  const [mode,setMode]=useState("note");
  const [title,setTitle]=useState("");
  const [content,setContent]=useState("");
  const [saving,setSaving]=useState(false);
  const [saveError,setSaveError]=useState("");
  const [question,setQuestion]=useState("");
  const [asking,setAsking]=useState(false);
  const [queryError,setQueryError]=useState("");
  const [result,setResult]=useState(null);
  const [filter,setFilter]=useState("all");
  const [search,setSearch]=useState("");
  const [deleteTarget,setDeleteTarget]=useState(null);
  const [deleting,setDeleting]=useState(null);
  const [retrying,setRetrying]=useState(null);
  const [submittedQuestion,setSubmittedQuestion]=useState("");
  const [expanded,setExpanded]=useState({});
  const [notice,setNotice]=useState(null);

  useEffect(()=>{
    if(!notice) return;
    const timer=setTimeout(()=>setNotice(null),4000);
    return ()=>clearTimeout(timer);
  },[notice]);

  useEffect(()=>startPolling("/health", status=>{
    setHealth(status);
    setHealthError("");
    return 60000;
  }, setHealthError),[]);

  useEffect(()=>startPolling("/items", next=>{
    setItems(next);
    setItemsError("");
    return next.some(i=>["queued","processing"].includes(i.status))
      ? 2200 : null;
  }, setItemsError),[itemsRevision]);
  const ready=items.filter(i=>i.status==="ready").length;
  const pending=items.filter(i=>["queued","processing"].includes(i.status)).length;
  const searchTerm=search.trim().toLowerCase();
  const visible=items.filter(i=>
    (filter==="all"||i.source_type===filter) &&
    (!searchTerm || [i.title,i.preview,i.source_url].some(v=>
      (v||"").toLowerCase().includes(searchTerm)))
  );
  async function addItem(event) {
    event.preventDefault();
    if(!content.trim())return;
    setSaveError("");setSaving(true);
    try{
      const item=await request("/ingest",{source_type:mode,content:content.trim(),title:title.trim()||null});
      setItems(prev=>[item,...prev.filter(i=>i.id!==item.id)]);
      setItemsRevision(v=>v+1);
      setTitle("");setContent("");
      setNotice({type:"success",message:"Source saved. Indexing started."});
    }catch(err){setSaveError(err.message);}finally{setSaving(false);}
  }
  async function retry(itemId) {
    setRetrying(itemId);setSaveError("");
    try{
      const item=await request("/items/"+itemId+"/retry",{});
      setItems(prev=>prev.map(i=>i.id===item.id?item:i));
      setItemsRevision(v=>v+1);
      setNotice({type:"success",message:"Indexing retry started."});
    }catch(err){setSaveError(err.message);}finally{setRetrying(null);}
  }
  async function deleteItem(itemId) {
    if(deleting||asking||retrying)return;
    setDeleting(itemId);
    try{
      await request("/items/"+encodeURIComponent(itemId),undefined,undefined,"DELETE");
      setItems(prev=>prev.filter(i=>i.id!==itemId));
      setItemsRevision(v=>v+1);
      setDeleteTarget(null);
      // Do not display an answer based on a now-deleted source.
      setResult(prev=>prev?.sources?.some(s=>s.item_id===itemId)?null:prev);
      setNotice({type:"success",message:"Source and indexed chunks deleted."});
    }catch(err){
      setNotice({type:"error",message:err.message});
      setItemsRevision(v=>v+1);
    }finally{setDeleting(null);}
  }
  async function ask(event) {
    event.preventDefault();
    const q=question.trim();
    if(!q||deleting)return;
    setAsking(true);setQueryError("");setResult(null);setSubmittedQuestion(q);
    try{setResult(await request("/query",{question:q,top_k:5}));}
    catch(err){setQueryError(err.message);}finally{setAsking(false);}
  }
  async function copyAnswer() {
    try {
      await navigator.clipboard.writeText(result.answer);
      setNotice({type:"success",message:"Answer copied."});
    } catch {
      setNotice({type:"error",message:"Could not copy automatically. Select the answer and copy it manually."});
    }
  }
  return <div className="app">
    <header className="topbar">
      <div className="brand"><div className="brand-icon"><Icon name="inbox" size={23}/></div><div><strong>Knowledge Inbox</strong><span>Personal knowledge workspace</span></div></div>
      <div className="service"><span className={"status-dot "+(connectionError?"down":health?.ai_configured?"up":"")}/>{connectionError?"Backend disconnected":health?.ai_configured?"AI connected":health?"API key required":"Connecting…"}</div>
    </header>
    <main className="workspace">
      <div className="intro"><div><h1>Your knowledge, searchable.</h1><p>Save notes and web pages. Find answers with sources you can verify.</p></div></div>
      <div className="overview" aria-label="Collection overview">
        <div className="metric"><div className="metric-icon"><Icon name="layers" size={21}/></div><div><span>Saved sources</span><strong>{items.length}</strong></div></div>
        <div className="metric"><div className="metric-icon ready-icon"><Icon name="check" size={21}/></div><div><span>Indexed and ready</span><strong>{ready}</strong></div></div>
        <div className="metric"><div className="metric-icon pending-icon"><Icon name="clock" size={21}/></div><div><span>Indexing</span><strong>{pending}</strong></div></div>
      </div>
      {connectionError&&<div className="alert error" role="alert"><Icon name="warning"/> Could not connect to the backend. Start FastAPI on port 8000.</div>}
      {health&&!health.ai_configured&&<div className="alert" role="alert"><Icon name="warning"/> Set GEMINI_API_KEY in backend/.env and restart the backend to index content and ask questions.</div>}
      <div className="columns">
        <section className="left">
          <div className="panel">
            <div className="panel-heading"><h2><Icon name="plus"/> Add content</h2><span className="subdued">Note or public URL</span></div>
            <div className="segmented" role="group" aria-label="Content type">
              <button type="button" className={mode==="note"?"selected":""} aria-pressed={mode==="note"} onClick={()=>{setMode("note");setContent("");setSaveError("");}}><Icon name="note"/> Note</button>
              <button type="button" className={mode==="url"?"selected":""} aria-pressed={mode==="url"} onClick={()=>{setMode("url");setContent("");setSaveError("");}}><Icon name="link"/> URL</button>
            </div>
            <form onSubmit={addItem}>
              <label htmlFor="title">Title <span className="optional">optional</span></label>
              <input id="title" placeholder="Give this source a name" maxLength={160} value={title} onChange={e=>setTitle(e.target.value)}/>
              <label htmlFor="content">{mode==="note"?"Note":"Public web address"}</label>
              {mode==="note"?<textarea id="content" rows={4} placeholder="Paste a note, meeting summary, or useful information…" maxLength={20000} required value={content} onChange={e=>setContent(e.target.value)}/>:<input id="content" required type="url" maxLength={2048} placeholder="https://example.com/article" value={content} onChange={e=>setContent(e.target.value)}/>}
              {mode==="url"&&<p className="hint">The server extracts readable text from public HTML pages.</p>}
              {saveError&&<p className="form-error" role="alert">{saveError}</p>}
              <button className="primary full" type="submit" disabled={saving||!content.trim()||!health?.ai_configured}><Icon name="plus"/>{saving?"Saving…":"Save to inbox"}</button>
            </form>
          </div>
          <div className="panel collection">
            <div className="panel-heading"><h2><Icon name="inbox"/> Saved content</h2><span className="subdued">{items.length} {items.length===1?"item":"items"}</span></div>
            <div className="source-search"><Icon name="search" size={16}/><input type="search" aria-label="Search saved content" placeholder="Search saved content…" value={search} onChange={e=>{setSearch(e.target.value);setDeleteTarget(null);}}/></div>
            <div className="collection-controls"><div className="filters" role="group" aria-label="Filter sources">{["all","note","url"].map(f=><button type="button" key={f} aria-pressed={filter===f} className={filter===f?"active":""} onClick={()=>setFilter(f)}>{f==="all"?"All":f==="note"?"Notes":"URLs"}</button>)}</div>{pending>0&&<span className="subdued">{pending} indexing</span>}</div>
            {!visible.length?<div className="empty small"><Icon name="inbox" size={26}/><p>{items.length?"No matching sources.":"No saved sources yet."}</p><span>{items.length?"Try a different search or filter.":"Add a note or URL above to get started."}</span></div>:<ul className="items">{visible.map(item=><li key={item.id}>
              <div className="item-icon"><Icon name={item.source_type==="note"?"note":"link"}/></div>
              <div className="item-content"><div className="item-row"><strong title={item.title}>{item.title}</strong><Status status={item.status}/>
              <button type="button" className="delete-source" aria-label={"Delete "+item.title} title={["queued","processing"].includes(item.status)?"Wait for indexing to finish":"Delete source"} disabled={!!deleting||asking||!!retrying||["queued","processing"].includes(item.status)} onClick={()=>setDeleteTarget(item.id)}><Icon name="trash" size={16}/></button></div><p className={expanded[item.id]?"preview expanded":"preview"}>{item.preview||item.source_url||"Waiting to index…"}</p><div className="item-meta"><span>{formatDate(item.created_at)}{item.status==="ready"?" · "+item.chunk_count+" chunks":""}</span><div className="item-actions">{item.preview&&<button type="button" className="text-button preview-toggle" aria-expanded={!!expanded[item.id]} onClick={()=>setExpanded(prev=>({...prev,[item.id]:!prev[item.id]}))}>{expanded[item.id]?"Less":"Preview"}<Icon name="chevron" size={13}/></button>}{item.source_url&&<SafeLink url={item.source_url}>Open</SafeLink>}</div></div>{deleteTarget===item.id&&<div className="delete-confirm" role="group" aria-label={"Confirm deletion of "+item.title}>
              <p>Delete this source and its indexed chunks? This cannot be undone.</p>
              <div><button type="button" className="secondary-button" disabled={!!deleting} onClick={()=>setDeleteTarget(null)}>Cancel</button>
              <button type="button" className="danger-button" disabled={!!deleting||asking||!!retrying||["queued","processing"].includes(item.status)} onClick={()=>deleteItem(item.id)}>{deleting===item.id?"Deleting…":"Delete source"}</button></div>
              </div>}{item.error&&<div className="item-error">{item.error}<button className="text-button" onClick={()=>retry(item.id)} disabled={!!retrying||!!deleting}><Icon name="refresh" size={14}/> {retrying===item.id?"Retrying…":"Retry"}</button></div>}</div>
            </li>)}</ul>}
          </div>
        </section>
        <section className="right">
          <div className="panel ask-panel">
            <div className="panel-heading"><h2><Icon name="sparkle"/> Ask your inbox</h2><span className="tag"><Icon name="check" size={13}/> Source-grounded</span></div>
            <p className="panel-description">Answers use your indexed content and include source citations.</p>
            <form onSubmit={ask} className="ask-form">
              <label htmlFor="question">Your question</label>
              <textarea id="question" rows={3} required maxLength={1500} value={question} onChange={e=>setQuestion(e.target.value)} placeholder="What do my notes say about…?" onKeyDown={e=>{if((e.ctrlKey||e.metaKey)&&e.key==="Enter"){e.preventDefault();if(!asking&&!deleting&&ready>0&&health?.ai_configured&&question.trim())e.currentTarget.form.requestSubmit();}}}/>
              <div className="ask-actions"><span className="subdued">{ready ? ready+" indexed "+(ready===1?"source":"sources")+" available" : "Save a source to start asking"}</span><button className="primary" type="submit" disabled={asking||!!deleting||ready===0||!question.trim()||!health?.ai_configured}><Icon name="send"/>{asking?"Thinking…":"Ask question"}</button></div>
            </form>
            <div className="answer-area" aria-live="polite">
              {queryError&&<div className="alert error" role="alert">{queryError}</div>}
              {asking&&<div className="empty"><div className="spinner"/><p>Finding relevant information…</p><span>Retrieving chunks and generating an answer.</span></div>}
              {!asking&&!result&&!queryError&&<div className="empty answer-empty"><div className="empty-symbol"><Icon name="sparkle" size={29}/></div><p>Ask anything about your saved content</p><span>Your answer and its source excerpts will appear here.</span></div>}
              {result&&<article>
                <div className="question-summary">{submittedQuestion}</div>
                <div className="answer-heading"><div className={"answer-label "+(result.grounded?"":"insufficient")}><Icon name={result.grounded?"check":"warning"}/>{result.grounded?"Grounded answer":"Not enough information"}</div><button type="button" className="secondary-button copy-button" onClick={copyAnswer}><Icon name="copy" size={15}/> Copy</button></div>
                <div className="answer-text">{result.answer.split(/(\[\d+\])/g).map((part,i)=>/^\[\d+\]$/.test(part)?<a className="citation" key={i} href={"#source-"+part.slice(1,-1)}>{part}</a>:<React.Fragment key={i}>{part}</React.Fragment>)}</div>
                {!!result.sources.length&&<div className="source-list"><h3>Cited sources <span>{result.sources.length}</span></h3>{result.sources.map(s=><div key={s.citation} id={"source-"+s.citation} className="source"><div className="source-top"><span className="source-number">{s.citation}</span><strong>{s.title}</strong><span className="source-score" title="Cosine similarity (not confidence)">cosine {s.score.toFixed(2)}</span></div><p>{s.snippet}</p><div className="item-meta"><span>Chunk {s.chunk_index+1} · {s.source_type==="note"?"Note":"Web page"}</span>{s.source_url&&<SafeLink url={s.source_url}>View original</SafeLink>}</div></div>)}</div>}
              </article>}
            </div>
          </div>
        </section>
      </div>
      <footer>AI Knowledge Inbox <span>·</span> Local single-user workspace</footer>
    </main>
    {notice&&<div className={"toast "+notice.type} role={notice.type==="error"?"alert":"status"}><Icon name={notice.type==="error"?"warning":"check"}/><span>{notice.message}</span><button type="button" aria-label="Dismiss notification" onClick={()=>setNotice(null)}><Icon name="close" size={16}/></button></div>}
  </div>;
}
createRoot(document.getElementById("root")).render(<App/>);

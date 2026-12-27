import { useState, useEffect } from "react";
import { useDataProvider, type RaRecord } from "react-admin";
import type { AuthClient } from "./dataProvider";
import "./tools.css";

type Row = RaRecord;
type Props = { role: string; clientId: string | null; clients: AuthClient[]; onSessionRefresh: () => Promise<void> };
export default function DemoTools({role,clientId,clients,onSessionRefresh}: Props) {
  const provider = useDataProvider();
  const [rows,setRows] = useState<Record<string,Row[]>>({});
  const [loading,setLoading] = useState(true), [busy,setBusy] = useState(false);
  const [error,setError] = useState(""), [message,setMessage] = useState("");
  const [cid,setCid] = useState(clientId || clients[0]?.id || "");
  const [username,setUsername] = useState(""), [accountName,setAccountName] = useState("");
  const [clientName,setClientName] = useState(""), [resetPassword,setResetPassword] = useState("");
  const [initialPassword,setInitialPassword] = useState(""), [newRole,setNewRole] = useState("user");
  const [owner,setOwner] = useState(""), [accountant,setAccountant] = useState("");
  const [resetUser,setResetUser] = useState("");
  const resources = role === "admin" ? ["UserProfile","Client","AccountantAssignment","Role"] : [];
  async function refresh() {
    setLoading(true);setError("");
    try {
      const entries = await Promise.all(resources.map(async resource => {
        const result = await provider.getList(resource,{pagination:{page:1,perPage:50},sort:{field:"id",order:"ASC"},filter:{}});
        return [resource,result.data] as const;
      }));
      setRows(Object.fromEntries(entries));
    } catch (e) { setError(e instanceof Error ? e.message : "Unable to load records"); }
    finally { setLoading(false); }
  }
  useEffect(() => { setInitialPassword("");setResetPassword("");void refresh(); }, [role,clientId]);
  async function act(work:()=>Promise<unknown>, success="Saved") {
    if(busy)return;setBusy(true);setError("");setMessage("");
    try {
      await work();
      await onSessionRefresh();
      setMessage(success);
      await refresh();
    }
    catch(e) {setError(e instanceof Error ? e.message : "The action failed. Reload before retrying.");}
    finally {setBusy(false);}
  }
  const users=rows.UserProfile || [], allClients=rows.Client || [];
  const clientLabel=(id:unknown)=>clients.find(c=>c.id===String(id))?.name || allClients.find(c=>String(c.id)===String(id))?.name || "Assigned client";
  function selectClient(value:string,change:(value:string)=>void) {
    return <select required aria-label="Client" value={value} onChange={e=>change(e.target.value)}><option value="">Choose client</option>{allClients.map(c=><option key={c.id} value={c.id}>{c.name}</option>)}</select>;
  }
  function selectUser(value:string,change:(value:string)=>void,filter?:string) {
    return <select required aria-label={filter === "accountant" ? "Accountant" : filter === "user" ? "Client owner" : "Account"} value={value} onChange={e=>change(e.target.value)}><option value="">Choose {filter || "account"}</option>{users.filter(u=>!filter||u.role_id===filter).map(u=><option key={u.id} value={u.id}>{u.name} · {u.username}</option>)}</select>;
  }
  if (role !== "admin") return <p role="alert">Administrator access required.</p>;
  const assigned = (rows.AccountantAssignment || []).some(a => a.accountant_id === accountant && a.client_id === cid);
  return <section className="demoTools" aria-busy={loading||busy}>
    <h1>People &amp; access</h1><p>Manage accounts, client ownership and accountant assignments.</p>
    {error && <p className="toolError" role="alert">{error}</p>}{message && <p role="status">{message}</p>}
    {loading && <p role="status">Loading…</p>}
      <div className="toolCards">
        <form className="toolCard toolForm" onSubmit={e=>{e.preventDefault();void act(async()=>{await provider.execute("UserProfile",{action:"provision",args:{username,name:accountName,password:initialPassword,role:newRole}});setInitialPassword("");setUsername("");setAccountName("");},"Account created");}}>
          <h2>Create account</h2><label>Username<input required pattern="[a-z][a-z0-9_-]{2,40}" value={username} onChange={e=>setUsername(e.target.value)}/></label><label>Display name<input required maxLength={100} value={accountName} onChange={e=>setAccountName(e.target.value)}/></label><label>Initial password<input type="password" autoComplete="new-password" required minLength={12} value={initialPassword} onChange={e=>setInitialPassword(e.target.value)}/></label><label>Role<select value={newRole} onChange={e=>setNewRole(e.target.value)}>{["user","accountant","admin"].map(r=><option key={r} value={r}>{r}</option>)}</select></label><button disabled={busy}>Create account</button>
        </form>
        <form className="toolCard toolForm" onSubmit={e=>{e.preventDefault();void act(async()=>{await provider.create("Client",{data:{name:clientName,owner_id:owner}});setClientName("");},"Client created");}}><h2>Create client</h2><label>Client name<input required value={clientName} onChange={e=>setClientName(e.target.value)}/></label><label>Regular user who owns this client{selectUser(owner,setOwner,"user")}</label><button disabled={busy||!!clientId}>Create client</button>{clientId&&<small>Select All clients before creating a new client.</small>}</form>
        <form className="toolCard toolForm" onSubmit={e=>{e.preventDefault();void act(()=>provider.create("AccountantAssignment",{data:{accountant_id:accountant,client_id:cid}}),"Accountant assigned");}}><h2>Assign accountant</h2><label>Accountant{selectUser(accountant,setAccountant,"accountant")}</label><label>Client{selectClient(cid,setCid)}</label><button disabled={busy||assigned||loading}>Grant access</button>{assigned && <small>This accountant already has access.</small>}</form>
        <form className="toolCard toolForm" onSubmit={e=>{e.preventDefault();void act(async()=>{await provider.execute("UserProfile",{id:resetUser,action:"password",args:{password:resetPassword}});setResetPassword("");},"Password reset and previous sessions revoked");}}><h2>Reset password</h2><label>Account{selectUser(resetUser,setResetUser)}</label><label>New password<input type="password" autoComplete="new-password" minLength={12} required value={resetPassword} onChange={e=>setResetPassword(e.target.value)}/></label><button disabled={busy}>Reset and revoke sessions</button></form>
      </div>
      <section className="toolCard"><h2>Accounts</h2><p>Role changes revoke the account’s existing sessions.</p>{users.map(u=><div className="toolRow" key={u.id}><span>{u.name} · {u.username}</span><select aria-label={`Role for ${u.username}`} value={u.role_id} disabled={busy} onChange={e=>void act(()=>provider.update("UserProfile",{id:u.id,data:{role_id:e.target.value},previousData:{id:u.id}}))}>{["admin","accountant","user"].map(r=><option key={r} value={r}>{r}</option>)}</select></div>)}</section>
      <section className="toolCard"><h2>Assigned accountants</h2>{!(rows.AccountantAssignment||[]).length&&<p>No assignments in this client scope.</p>}{(rows.AccountantAssignment||[]).map(a=><div key={a.id} className="toolRow"><span>{users.find(u=>u.id===a.accountant_id)?.name || "Accountant"} → {clientLabel(a.client_id)}</span><button disabled={busy} onClick={()=>{if(confirm("Revoke this accountant’s client access?"))void act(()=>provider.delete("AccountantAssignment",{id:a.id,previousData:a}),"Access revoked");}}>Revoke access</button></div>)}</section>
      <p className="toolFootnote">Showing up to 50 records per resource. More administration operations are available in <a href="/docs" target="_blank" rel="noreferrer">API documentation</a>.</p>
  </section>;
}

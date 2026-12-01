'use client';
import {useCallback,useEffect,useMemo,useState} from "react";
import {createWorkflowApi} from "@salesx-ai/api-client";
import type {DeadLetterHistory} from "@salesx-ai/api-contracts";
import type {ApprovalRecord,DeadLetterRecord,ScheduledJobExecution,ScheduledJobSummary,WorkflowActionDescriptor,WorkflowDefinitionSummary,WorkflowRunSummary,WorkflowRunDetail,ApprovalDetail} from "@salesx-ai/api-client";
import {useSalesXAuth} from "@/components/providers/AppProviders";
import {useSalesXRealtime} from "@/components/realtime/useSalesXRealtime";
import {WebPushControls} from "@/components/notifications/WebPushControls";

type Tab="workflows"|"runs"|"schedules"|"approvals"|"deadletters";
type StepType="action"|"condition"|"approval"|"delay"|"event";
const tabs:{id:Tab;label:string;action:string}[]=[
{id:"workflows",label:"Workflows",action:"workflow.definitions.read"},
{id:"runs",label:"Execution History",action:"workflow.runs.read"},
{id:"schedules",label:"Scheduled Jobs",action:"workflow.schedules.read"},
{id:"approvals",label:"Approval Inbox",action:"workflow.approvals.read"},
{id:"deadletters",label:"Dead Letters",action:"workflow.dead_letters.read"}];
const btn="rounded-lg border border-[var(--color-border)] px-3 py-2 text-sm font-medium hover:bg-[var(--color-surface-subtle)] disabled:opacity-50";
const primary="rounded-lg bg-[var(--color-brand-600)] px-3 py-2 text-sm font-semibold text-white disabled:opacity-50";
const field="w-full rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] px-3 py-2 text-sm";
const panel="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-4";
const key=()=>globalThis.crypto?.randomUUID?.()||("wf-"+Date.now()+"-"+Math.random().toString(36).slice(2));
const parse=(s:string)=>{const x=JSON.parse(s);if(!x||typeof x!=="object"||Array.isArray(x))throw new Error("Input harus JSON object.");return x as Record<string,unknown>};
const date=(s:string|null|undefined)=>s?new Date(s).toLocaleString("id-ID",{dateStyle:"medium",timeStyle:"short"}):"—";
const toDateTimeLocal=(value:string|null|undefined,zone:string)=>{
 if(!value)return "";
 const parts=new Intl.DateTimeFormat("en-CA",{timeZone:zone,year:"numeric",month:"2-digit",day:"2-digit",hour:"2-digit",minute:"2-digit",hourCycle:"h23"}).formatToParts(new Date(value));
 const fields=Object.fromEntries(parts.map(part=>[part.type,part.value]));
 return `${fields.year}-${fields.month}-${fields.day}T${fields.hour}:${fields.minute}`;
};
const localDateTimeToIso=(value:string,zone:string)=>{
 const match=/^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})$/.exec(value);
 if(!match)throw new Error("Waktu jadwal tidak valid.");
 const target=Date.UTC(Number(match[1]),Number(match[2])-1,Number(match[3]),Number(match[4]),Number(match[5]));
 let guess=target;
 for(let attempt=0;attempt<5;attempt++){
  const parts=new Intl.DateTimeFormat("en-CA",{timeZone:zone,year:"numeric",month:"2-digit",day:"2-digit",hour:"2-digit",minute:"2-digit",hourCycle:"h23"}).formatToParts(new Date(guess));
  const fields=Object.fromEntries(parts.map(part=>[part.type,part.value]));
  const represented=Date.UTC(Number(fields.year),Number(fields.month)-1,Number(fields.day),Number(fields.hour),Number(fields.minute));
  const difference=target-represented;
  if(difference===0)break;
  guess+=difference;
 }
 if(toDateTimeLocal(new Date(guess).toISOString(),zone)!==value)throw new Error("Waktu lokal tidak valid atau tidak tersedia pada timezone yang dipilih.");
 return new Date(guess).toISOString();
};

export function WorkflowCenter(){
 const auth=useSalesXAuth();
 const api=useMemo(()=>auth.apiClient&&auth.activeOrganizationId?createWorkflowApi(auth.apiClient,auth.activeOrganizationId):null,[auth.apiClient,auth.activeOrganizationId]);
 const [tab,setTab]=useState<Tab>("workflows"),[loading,setLoading]=useState(false),[saving,setSaving]=useState(false),[error,setError]=useState<string|null>(null),[notice,setNotice]=useState<string|null>(null);
 const [workflows,setWorkflows]=useState<WorkflowDefinitionSummary[]>([]),[actions,setActions]=useState<WorkflowActionDescriptor[]>([]),[runs,setRuns]=useState<WorkflowRunSummary[]>([]),[jobs,setJobs]=useState<ScheduledJobSummary[]>([]),[approvals,setApprovals]=useState<ApprovalRecord[]>([]),[dead,setDead]=useState<DeadLetterRecord[]>([]);
 const [runDetail,setRunDetail]=useState<WorkflowRunDetail|null>(null),[approvalDetail,setApprovalDetail]=useState<ApprovalDetail|null>(null),[scheduleHistory,setScheduleHistory]=useState<ScheduledJobExecution[]>([]),[deadLetterHistory,setDeadLetterHistory]=useState<DeadLetterHistory|null>(null);
 const [selectedJob,setSelectedJob]=useState<string|null>(null),[selectedApproval,setSelectedApproval]=useState<string|null>(null),[selectedDeadLetter,setSelectedDeadLetter]=useState<string|null>(null);
 const [editingJob,setEditingJob]=useState<string|null>(null);
 const can=(id:string)=>auth.canPerformApiAction(id as Parameters<typeof auth.canPerformApiAction>[0]);
 const manageWorkflow=can("workflow.definitions.manage")||can("workflow.definitions.update")||can("workflow.definitions.status");
 const manageSchedule=can("workflow.schedules.manage")||can("workflow.schedules.edit")||can("workflow.schedules.update")||can("workflow.schedules.run")||can("workflow.schedules.delete");
 const decideApproval=can("workflow.approvals.decide");
 const refresh=useCallback(async()=>{
  if(!api||auth.status!=="authenticated"||!auth.activeOrganizationId)return;
  setLoading(true);
  try{
   const results=await Promise.all([
    can("workflow.definitions.read")?api.workflows():Promise.resolve([]),
    can("workflow.actions.read")?api.workflowActions():Promise.resolve([]),
    can("workflow.runs.read")?api.workflowRuns():Promise.resolve([]),
    can("workflow.schedules.read")?api.scheduledJobs():Promise.resolve([]),
    can("workflow.approvals.read")?api.approvals():Promise.resolve([]),
    can("workflow.dead_letters.read")?api.deadLetters():Promise.resolve([])
   ]);
   setWorkflows(results[0]);setActions(results[1]);setRuns(results[2]);setJobs(results[3]);setApprovals(results[4]);setDead(results[5]);setError(null);
  }catch(e){setError(e instanceof Error?e.message:"Gagal memuat workflow data.");}
  finally{setLoading(false);}
 },[api,auth.status,auth.activeOrganizationId,auth.canPerformApiAction]);
 const realtime=useSalesXRealtime(()=>{void refresh();});
 useEffect(()=>{void refresh()},[refresh]);
 useEffect(()=>{if(!api)return;const t=window.setInterval(()=>void refresh(),20000);return()=>window.clearInterval(t)},[api,refresh]);
 const runAction=async(fn:()=>Promise<unknown>,message:string)=>{setSaving(true);try{await fn();setNotice(message);setError(null);await refresh()}catch(e){setError(e instanceof Error?e.message:"Operasi gagal.")}finally{setSaving(false)}};

 const [wfKey,setWfKey]=useState(""),[wfName,setWfName]=useState(""),[wfDescription,setWfDescription]=useState(""),[trigger,setTrigger]=useState<"manual"|"event"|"schedule">("manual"),[triggerEvent,setTriggerEvent]=useState(""),[steps,setSteps]=useState<Record<string,unknown>[]>([]),[editing,setEditing]=useState<string|null>(null);
 const [stepType,setStepType]=useState<StepType>("action"),[stepKey,setStepKey]=useState("step_1"),[stepAction,setStepAction]=useState("notification.create"),[stepInput,setStepInput]=useState("{}"),[conditionPath,setConditionPath]=useState("payload.status"),[conditionValue,setConditionValue]=useState('"completed"'),[delay,setDelay]=useState("60"),[eventType,setEventType]=useState("");
 const addStep=()=>{try{let step:Record<string,unknown>={key:stepKey,type:stepType};if(stepType==="action")step={...step,action:stepAction,input:parse(stepInput)};if(stepType==="condition")step={...step,path:conditionPath,equals:JSON.parse(conditionValue)};if(stepType==="approval")step={...step,...parse(stepInput)};if(stepType==="delay")step={...step,delay_seconds:Number(delay)};if(stepType==="event")step={...step,event_type:eventType,payload:parse(stepInput)};if(steps.some(x=>x.key===stepKey))throw new Error("Step key harus unik.");setSteps(v=>[...v,step]);setStepKey("step_"+(steps.length+2));setError(null)}catch(e){setError(e instanceof Error?e.message:"Step tidak valid.")}};
 const editWorkflow=async(item:WorkflowDefinitionSummary)=>{if(!api)return;try{const detail=await api.workflowDetail(item.id);setEditing(item.id);setWfKey(item.workflow_key);setWfName(item.name);setWfDescription(item.description||"");setTrigger(item.trigger_type);setTriggerEvent(String(item.trigger_config?.event_type||""));setSteps(Array.isArray(detail.definition.steps)?detail.definition.steps as Record<string,unknown>[]:[])}catch(e){setError(e instanceof Error?e.message:"Gagal membuka draft.")}};
 const saveWorkflow=async()=>{if(!api)return;setSaving(true);try{if(!wfKey.trim()||!wfName.trim()||!steps.length)throw new Error("Key, nama, dan minimal satu step wajib diisi.");const triggerConfig=trigger==="event"?{event_type:triggerEvent}:{};const definition={steps};if(editing){await api.updateWorkflow(editing,{name:wfName,description:wfDescription||null,trigger_type:trigger,trigger_config:triggerConfig,definition});setNotice("Draft workflow diperbarui.")}else{await api.createWorkflow({workflow_key:wfKey,name:wfName,description:wfDescription||null,trigger_type:trigger,trigger_config:triggerConfig,definition});setNotice("Draft workflow dibuat.")}setEditing(null);setWfKey("");setWfName("");setWfDescription("");setTrigger("manual");setTriggerEvent("");setSteps([]);setError(null);await refresh()}catch(e){setError(e instanceof Error?e.message:"Workflow gagal disimpan.")}finally{setSaving(false)}};

 const [jobKey,setJobKey]=useState(""),[jobType,setJobType]=useState<"workflow.trigger"|"notification.create">("workflow.trigger"),[scheduleKind,setScheduleKind]=useState<"once"|"interval"|"daily"|"weekly"|"monthly">("daily"),[timezone,setTimezone]=useState("Asia/Jakarta"),[localTime,setLocalTime]=useState("09:00"),[interval,setInterval]=useState("3600"),[weekday,setWeekday]=useState("1"),[monthday,setMonthday]=useState("1"),[onceAt,setOnceAt]=useState(""),[parameters,setParameters]=useState("{}");
 const createSchedule=async()=>{if(!api)return;setSaving(true);try{
  if(!jobKey.trim())throw new Error("Job key wajib diisi.");
  if(scheduleKind==="once"&&(!onceAt||Number.isNaN(new Date(onceAt).getTime())))throw new Error("Waktu eksekusi satu kali tidak valid.");
  const params=parse(parameters);
  const payload={job_key:jobKey,job_type:jobType,schedule_kind:scheduleKind,timezone,
   local_time:scheduleKind==="once"||scheduleKind==="interval"?undefined:localTime,
   interval_seconds:scheduleKind==="interval"?Number(interval):undefined,
   day_of_week:scheduleKind==="weekly"?Number(weekday):undefined,
   day_of_month:scheduleKind==="monthly"?Number(monthday):undefined,
   next_run_at:scheduleKind==="once"?localDateTimeToIso(onceAt,timezone):undefined,parameters:params,max_attempts:8};
  if(editingJob){
   await api.updateScheduledJob(editingJob,payload);
   setNotice("Scheduled job diperbarui; riwayat eksekusi tetap dipertahankan.");
  }else{
   await api.createScheduledJob({...payload,job_type:jobType});
   setNotice("Scheduled job dibuat untuk worker backend.");
  }
  setEditingJob(null);setJobKey("");setParameters("{}");setError(null);await refresh();
 }catch(e){setError(e instanceof Error?e.message:"Gagal menyimpan schedule.")}finally{setSaving(false)}};

 const openRun=async(id:string)=>{if(!api)return;try{setRunDetail(await api.workflowRunDetail(id))}catch(e){setError(e instanceof Error?e.message:"Gagal membaca execution detail.")}};
 const openApproval=async(id:string)=>{if(!api)return;try{setApprovalDetail(await api.approvalDetail(id));setSelectedApproval(id)}catch(e){setError(e instanceof Error?e.message:"Gagal membaca approval detail.")}};
 const showHistory=async(id:string)=>{if(!api)return;try{setSelectedJob(id);setScheduleHistory(await api.scheduledJobExecutions(id))}catch(e){setError(e instanceof Error?e.message:"Gagal membaca job history.")}};
 const showDeadLetterHistory=async(resourceType:DeadLetterRecord["resource_type"],id:string)=>{if(!api)return;try{setSelectedDeadLetter(resourceType+":"+id);setDeadLetterHistory(await api.deadLetterHistory(resourceType,id))}catch(e){setError(e instanceof Error?e.message:"Gagal membaca dead-letter history.")}};
 const editSchedule=(job:ScheduledJobSummary)=>{
  setEditingJob(job.id);setJobKey(job.job_key);setJobType(job.job_type);
  setScheduleKind(job.schedule_kind);setTimezone(job.timezone);setLocalTime(job.local_time||"09:00");
  setInterval(String(job.interval_seconds||3600));setWeekday(String(job.day_of_week??1));
  setMonthday(String(job.day_of_month??1));setOnceAt(toDateTimeLocal(job.next_run_at,job.timezone));
  setParameters(JSON.stringify(job.parameters||{},null,2));setError(null);setNotice(null);
 };
 const [approvalReasons,setApprovalReasons]=useState<Record<string,string>>({}),[approvalResubmissions,setApprovalResubmissions]=useState<Record<string,string>>({}),[delegateId,setDelegateId]=useState(""),[deadReasons,setDeadReasons]=useState<Record<string,string>>({});
 const visibleTabs=tabs.filter(x=>can(x.action));
 if(auth.status==="loading")return <div className="p-8 text-sm">Memuat konteks akses…</div>;
 if(auth.status!=="authenticated")return <div className="p-8 text-sm">Silakan login untuk mengakses Workflow Center.</div>;
 if(!auth.activeOrganizationId)return <div className="p-8 text-sm">Pilih organisasi aktif terlebih dahulu.</div>;

 return <main className="mx-auto max-w-7xl space-y-5 p-4 md:p-6">
  <header className="flex flex-wrap items-start justify-between gap-3"><div><p className="text-xs font-semibold uppercase tracking-wider text-[var(--color-brand-600)]">Operations</p><h1 className="mt-1 text-2xl font-bold">Workflow & Automation</h1><p className="mt-1 text-sm text-[var(--color-text-muted)]">Kelola workflow, jadwal, approval, dan eksekusi worker pada organisasi aktif.</p></div><div className="flex items-center gap-2"><span className="text-xs text-[var(--color-text-muted)]">{realtime.connected?"Realtime connected":"Realtime reconnecting / polling"}</span><button className={btn} onClick={()=>void refresh()} disabled={loading}>{loading?"Memuat…":"Refresh"}</button></div></header>
  {error&&<div role="alert" className="rounded-lg border border-red-300 bg-red-50 p-3 text-sm text-red-800">{error}</div>}
  {notice&&<div role="status" className="rounded-lg border border-[var(--color-border)] bg-[var(--color-surface-subtle)] p-3 text-sm">{notice}</div>}
  {auth.hasPermission("notification:manage")&&<WebPushControls/>}
  <nav className="flex flex-wrap gap-2 border-b border-[var(--color-border)] pb-3">{visibleTabs.map(x=><button key={x.id} className={tab===x.id?primary:btn} onClick={()=>setTab(x.id)}>{x.label}</button>)}</nav>

  {tab==="workflows"&&<section className="space-y-4">
   {manageWorkflow&&<div className={panel}><div className="flex justify-between"><h2 className="font-semibold">{editing?"Edit Draft Workflow":"Workflow Builder"}</h2>{editing&&<button className={btn} onClick={()=>{setEditing(null);setSteps([]);setWfKey("");setWfName("")}}>Cancel edit</button>}</div>
    <div className="mt-3 grid gap-3 md:grid-cols-2">
     <label className="text-sm">Workflow key<input className={field+" mt-1"} value={wfKey} disabled={Boolean(editing)} onChange={e=>setWfKey(e.target.value)} placeholder="sales.order-follow-up"/></label>
     <label className="text-sm">Name<input className={field+" mt-1"} value={wfName} onChange={e=>setWfName(e.target.value)}/></label>
     <label className="text-sm">Trigger<select className={field+" mt-1"} value={trigger} onChange={e=>setTrigger(e.target.value as typeof trigger)}><option value="manual">Manual</option><option value="event">Business event</option><option value="schedule">Schedule</option></select></label>
     {trigger==="event"&&<label className="text-sm">Event type<input className={field+" mt-1"} value={triggerEvent} onChange={e=>setTriggerEvent(e.target.value)} placeholder="commerce.order.status.history.created"/></label>}
     <label className="text-sm md:col-span-2">Description<textarea className={field+" mt-1"} rows={2} value={wfDescription} onChange={e=>setWfDescription(e.target.value)}/></label>
    </div>
    <div className="mt-4 rounded-lg border border-[var(--color-border)] p-3"><div className="flex justify-between"><h3 className="text-sm font-semibold">Steps ({steps.length})</h3><span className="text-xs text-[var(--color-text-muted)]">Linear durable execution</span></div>
     <div className="mt-3 grid gap-2 md:grid-cols-3"><label className="text-sm">Step key<input className={field+" mt-1"} value={stepKey} onChange={e=>setStepKey(e.target.value)}/></label><label className="text-sm">Type<select className={field+" mt-1"} value={stepType} onChange={e=>setStepType(e.target.value as StepType)}><option value="action">Business action</option><option value="condition">Condition</option><option value="approval">Approval gate</option><option value="delay">Delay</option><option value="event">Emit event</option></select></label>
     {stepType==="action"&&<label className="text-sm">Action registry<select className={field+" mt-1"} value={stepAction} onChange={e=>setStepAction(e.target.value)}>{actions.map(a=><option key={a.action_key}>{a.action_key}</option>)}</select></label>}
     {stepType==="condition"&&<><label className="text-sm">Input path<input className={field+" mt-1"} value={conditionPath} onChange={e=>setConditionPath(e.target.value)}/></label><label className="text-sm">Equals JSON<input className={field+" mt-1"} value={conditionValue} onChange={e=>setConditionValue(e.target.value)}/></label></>}
     {stepType==="delay"&&<label className="text-sm">Delay seconds<input type="number" min="0" max="2592000" className={field+" mt-1"} value={delay} onChange={e=>setDelay(e.target.value)}/></label>}
     {stepType==="event"&&<label className="text-sm">Event type<input className={field+" mt-1"} value={eventType} onChange={e=>setEventType(e.target.value)}/></label>}</div>
     {(stepType==="action"||stepType==="approval"||stepType==="event")&&<label className="mt-2 block text-sm">Input / payload JSON<textarea className={field+" mt-1 font-mono text-xs"} rows={4} value={stepInput} onChange={e=>setStepInput(e.target.value)}/></label>}
     <div className="mt-3 flex justify-end"><button className={btn} onClick={addStep}>Add step</button></div>
     <ol className="mt-3 space-y-2">{steps.map((step,i)=><li key={String(step.key)} className="flex justify-between rounded-lg bg-[var(--color-surface-subtle)] p-2 text-sm"><span><b>{i+1}. {String(step.key)}</b><span className="ml-2 text-xs text-[var(--color-text-muted)]">{String(step.type)} {step.action?"· "+String(step.action):""}</span></span><button className="text-xs text-red-600" onClick={()=>setSteps(v=>v.filter(x=>x.key!==step.key))}>Remove</button></li>)}</ol>
    </div><div className="mt-3 flex justify-end"><button className={primary} disabled={saving} onClick={()=>void saveWorkflow()}>{saving?"Saving…":editing?"Save draft":"Create draft"}</button></div>
   </div>}
   <div className="grid gap-3 md:grid-cols-2">{workflows.map(item=><article key={item.id} className={panel}><div className="flex justify-between gap-2"><div><h3 className="font-semibold">{item.name}</h3><p className="text-xs text-[var(--color-text-muted)]">{item.workflow_key} · v{item.version} · {item.trigger_type}</p></div><span className="rounded-full bg-[var(--color-surface-subtle)] px-2 py-1 text-xs">{item.status}</span></div><p className="mt-2 text-xs text-[var(--color-text-muted)]">Updated {date(item.updated_at)}</p><div className="mt-3 flex flex-wrap gap-2">{item.status==="active"&&can("workflow.runs.create")&&<button className={primary} onClick={()=>void runAction(()=>api!.startWorkflow(item.id,{idempotency_key:key(),input:{}}),"Workflow run queued.")}>Run now</button>}{manageWorkflow&&item.status==="draft"&&<button className={btn} onClick={()=>void editWorkflow(item)}>Edit</button>}{manageWorkflow&&item.status!=="archived"&&<button className={btn} onClick={()=>void runAction(()=>api!.setWorkflowStatus(item.id,item.status==="active"?"paused":"active"),"Workflow status updated.")}>{item.status==="active"?"Pause":"Activate"}</button>}{manageWorkflow&&item.status!=="archived"&&<button className={btn} onClick={()=>void runAction(()=>api!.setWorkflowStatus(item.id,"archived"),"Workflow archived.")}>Archive</button>}</div></article>)}</div>
   {!workflows.length&&<p className="text-sm text-[var(--color-text-muted)]">Belum ada workflow.</p>}
  </section>}

  {tab==="runs"&&<section className="space-y-3">{runs.map(run=><article key={run.id} className={panel}><div className="flex justify-between gap-2"><div><h3 className="font-semibold">{run.name||run.workflow_key||"Workflow run"}</h3><p className="text-xs text-[var(--color-text-muted)]">{run.id} · {date(run.created_at)}</p></div><span className="text-xs">{run.status}</span></div><p className="mt-2 text-xs text-[var(--color-text-muted)]">Step {run.current_step_key||"—"} · Retry {run.attempt_count} · {run.last_error_code||"No error"}</p><div className="mt-3 flex gap-2"><button className={btn} onClick={()=>void openRun(run.id)}>Details</button>{manageWorkflow&&["queued","retrying","waiting_approval"].includes(run.status)&&<button className={btn} onClick={()=>void runAction(()=>api!.cancelWorkflowRun(run.id),"Run cancelled.")}>Cancel</button>}</div></article>)}{runDetail&&<div className={panel}><div className="flex justify-between"><h3 className="font-semibold">Execution detail</h3><button className={btn} onClick={()=>setRunDetail(null)}>Close</button></div><pre className="mt-2 overflow-auto rounded bg-[var(--color-surface-subtle)] p-3 text-xs">{JSON.stringify(runDetail.run,null,2)}</pre>{runDetail.steps.map(step=><div key={step.id} className="mt-2 rounded border border-[var(--color-border)] p-3 text-sm"><b>{step.step_order+1}. {step.step_key}</b> · {step.status}<p className="text-xs text-[var(--color-text-muted)]">{step.step_type} · attempt {step.attempt_count}/{step.max_attempts}</p>{step.last_error_message&&<p className="text-xs text-red-600">{step.last_error_message}</p>}</div>)}</div>}{!runs.length&&<p className="text-sm text-[var(--color-text-muted)]">Belum ada execution history.</p>}</section>}

  {tab==="schedules"&&<section className="space-y-4">
   {manageSchedule&&<div className={panel}><div className="flex items-center justify-between gap-2"><h2 className="font-semibold">{editingJob?"Edit scheduled job":"Create scheduled job"}</h2>{editingJob&&<button className={btn} onClick={()=>{setEditingJob(null);setJobKey("");setParameters("{}")}}>Cancel edit</button>}</div><div className="mt-3 grid gap-3 md:grid-cols-3"><label className="text-sm">Job key<input className={field+" mt-1"} value={jobKey} onChange={e=>setJobKey(e.target.value)}/></label><label className="text-sm">Job type<select className={field+" mt-1"} value={jobType} onChange={e=>setJobType(e.target.value as typeof jobType)}><option value="workflow.trigger">Trigger workflow</option><option value="notification.create">Create notification</option></select></label><label className="text-sm">Schedule<select className={field+" mt-1"} value={scheduleKind} onChange={e=>setScheduleKind(e.target.value as typeof scheduleKind)}><option value="once">Once</option><option value="interval">Interval</option><option value="daily">Daily</option><option value="weekly">Weekly</option><option value="monthly">Monthly</option></select></label><label className="text-sm">Timezone<input className={field+" mt-1"} value={timezone} onChange={e=>setTimezone(e.target.value)}/></label>{scheduleKind==="once"&&<label className="text-sm">Run at<input type="datetime-local" className={field+" mt-1"} value={onceAt} onChange={e=>setOnceAt(e.target.value)}/></label>}{scheduleKind==="interval"&&<label className="text-sm">Interval seconds<input type="number" min="30" max="2592000" className={field+" mt-1"} value={interval} onChange={e=>setInterval(e.target.value)}/></label>}{scheduleKind!=="once"&&scheduleKind!=="interval"&&<label className="text-sm">Local time<input type="time" className={field+" mt-1"} value={localTime} onChange={e=>setLocalTime(e.target.value)}/></label>}{scheduleKind==="weekly"&&<label className="text-sm">Day (0=Sun)<input type="number" min="0" max="6" className={field+" mt-1"} value={weekday} onChange={e=>setWeekday(e.target.value)}/></label>}{scheduleKind==="monthly"&&<label className="text-sm">Day of month<input type="number" min="1" max="31" className={field+" mt-1"} value={monthday} onChange={e=>setMonthday(e.target.value)}/></label>}</div><label className="mt-3 block text-sm">Parameters JSON<textarea className={field+" mt-1 font-mono text-xs"} rows={4} value={parameters} onChange={e=>setParameters(e.target.value)} placeholder={jobType==="workflow.trigger"?'{"workflow_id":"...","input":{}}':'{"recipient_user_id":"...","title":"..."}'}/></label><div className="mt-3 flex justify-end"><button className={primary} disabled={saving} onClick={()=>void createSchedule()}>{saving?"Saving…":editingJob?"Save schedule":"Create schedule"}</button></div></div>}
   {jobs.map(job=><article key={job.id} className={panel}><div className="flex justify-between gap-2"><div><h3 className="font-semibold">{job.job_key}</h3><p className="text-xs text-[var(--color-text-muted)]">{job.job_type} · {job.schedule_kind} · {job.timezone}</p></div><span className="text-xs">{job.enabled?"enabled":"disabled"}</span></div><p className="mt-2 text-xs text-[var(--color-text-muted)]">Next run {date(job.next_run_at)}</p><div className="mt-3 flex flex-wrap gap-2"><button className={btn} onClick={()=>void showHistory(job.id)}>Execution history</button>{manageSchedule&&<><button className={btn} onClick={()=>editSchedule(job)}>Edit</button><button className={btn} onClick={()=>void runAction(()=>api!.setScheduledJobEnabled(job.id,!job.enabled),"Schedule status updated.")}>{job.enabled?"Disable":"Enable"}</button><button className={btn} onClick={()=>void runAction(()=>api!.runScheduledJobNow(job.id),"Manual run queued.")}>Run now</button><button className={btn} onClick={()=>void runAction(()=>api!.archiveScheduledJob(job.id),"Schedule archived; history retained.")}>Archive</button></>}</div></article>)}
   {selectedJob&&<div className={panel}><div className="flex justify-between"><h3 className="font-semibold">Execution history</h3><button className={btn} onClick={()=>{setSelectedJob(null);setScheduleHistory([])}}>Close</button></div><pre className="mt-2 overflow-auto rounded bg-[var(--color-surface-subtle)] p-3 text-xs">{JSON.stringify(scheduleHistory,null,2)}</pre></div>}
   {!jobs.length&&<p className="text-sm text-[var(--color-text-muted)]">Belum ada scheduled jobs.</p>}
  </section>}

  {tab==="approvals"&&<section className="space-y-3">{approvals.map(item=><article key={item.id} className={panel}><div className="flex justify-between gap-2"><div><h3 className="font-semibold">{item.resource_type} · {item.id.slice(0,8)}</h3><p className="text-xs text-[var(--color-text-muted)]">Created {date(item.created_at)} · Assignee {item.assigned_to||"Unassigned"}</p></div><span className="text-xs">{item.status}</span></div><pre className="mt-2 overflow-auto rounded bg-[var(--color-surface-subtle)] p-2 text-xs">{JSON.stringify(item.request_payload,null,2)}</pre>{decideApproval&&item.status==="pending"&&<label className="mt-3 block text-sm">Decision reason (required)<textarea className={field+" mt-1"} rows={2} value={approvalReasons[item.id]||""} onChange={e=>setApprovalReasons(v=>({...v,[item.id]:e.target.value}))} placeholder="Explain the decision or requested revision"/></label>}{can("workflow.approvals.resubmit")&&item.status==="revision_requested"&&<label className="mt-3 block text-sm">Revised request payload (JSON)<textarea className={field+" mt-1 font-mono text-xs"} rows={4} value={approvalResubmissions[item.id]??JSON.stringify(item.request_payload,null,2)} onChange={e=>setApprovalResubmissions(v=>({...v,[item.id]:e.target.value}))}/></label>}<div className="mt-3 flex flex-wrap gap-2"><button className={btn} onClick={()=>void openApproval(item.id)}>Detail/history</button>{can("workflow.approvals.resubmit")&&item.status==="revision_requested"&&<button className={primary} disabled={saving} onClick={()=>void runAction(()=>api!.resubmitApproval(item.id,parse(approvalResubmissions[item.id]??JSON.stringify(item.request_payload))).then(()=>setApprovalResubmissions(v=>({...v,[item.id]:""}))),"Revised request resubmitted.")}>Resubmit</button>}{decideApproval&&item.status==="pending"&&<><button className={primary} disabled={(approvalReasons[item.id]||"").trim().length<3||saving} onClick={()=>void runAction(()=>api!.decideApproval(item.id,"approved",(approvalReasons[item.id]||"").trim()).then(()=>setApprovalReasons(v=>({...v,[item.id]:""}))),"Approval approved.")}>Approve</button><button className={btn} disabled={(approvalReasons[item.id]||"").trim().length<3||saving} onClick={()=>void runAction(()=>api!.decideApproval(item.id,"rejected",(approvalReasons[item.id]||"").trim()).then(()=>setApprovalReasons(v=>({...v,[item.id]:""}))),"Approval rejected.")}>Reject</button><button className={btn} disabled={(approvalReasons[item.id]||"").trim().length<3||saving} onClick={()=>void runAction(()=>api!.requestApprovalRevision(item.id,(approvalReasons[item.id]||"").trim()).then(()=>setApprovalReasons(v=>({...v,[item.id]:""}))),"Revision requested.")}>Request revision</button>{can("workflow.approvals.delegate")&&<button className={btn} onClick={()=>setSelectedApproval(item.id)}>Delegate</button>}</>}</div>{selectedApproval===item.id&&can("workflow.approvals.delegate")&&item.status==="pending"&&<div className="mt-3 grid gap-2 md:grid-cols-2"><input className={field} value={delegateId} onChange={e=>setDelegateId(e.target.value)} placeholder="Delegate user UUID"/><button className={btn} disabled={!delegateId.trim()||(approvalReasons[item.id]||"").trim().length<3||saving} onClick={()=>void runAction(()=>api!.delegateApproval(item.id,delegateId.trim(),(approvalReasons[item.id]||"").trim()).then(()=>{setApprovalReasons(v=>({...v,[item.id]:""}));setDelegateId("")}),"Approval delegated.")}>Confirm delegation</button></div>}</article>)}{approvalDetail&&<div className={panel}><div className="flex justify-between"><h3 className="font-semibold">Approval history</h3><button className={btn} onClick={()=>{setApprovalDetail(null);setSelectedApproval(null)}}>Close</button></div><pre className="mt-2 overflow-auto rounded bg-[var(--color-surface-subtle)] p-3 text-xs">{JSON.stringify(approvalDetail,null,2)}</pre></div>}{!approvals.length&&<p className="text-sm text-[var(--color-text-muted)]">Tidak ada approval untuk akun ini.</p>}</section>}

  {tab==="deadletters"&&<section className="space-y-3">{dead.map(item=><article key={item.resource_type+item.id} className={panel}><div className="flex justify-between gap-2"><div><h3 className="font-semibold">{item.title}</h3><p className="text-xs text-[var(--color-text-muted)]">{item.resource_type} · {item.id} · {date(item.failed_at)}</p></div><span className="text-xs text-red-700">{item.error_code||"failed"} · {item.retry_count}/{item.max_attempts}</span></div><p className="mt-2 text-sm text-red-700">{item.error_message||"No error detail"}</p><p className="text-xs text-[var(--color-text-muted)]">Correlation {item.correlation_id||"—"}</p><details className="mt-2"><summary className="cursor-pointer text-sm">Safe payload</summary><pre className="mt-2 overflow-auto rounded bg-[var(--color-surface-subtle)] p-3 text-xs">{JSON.stringify(item.payload,null,2)}</pre></details><label className="mt-3 block text-sm">Operator reason (required)<textarea className={field+" mt-1"} rows={2} value={deadReasons[item.resource_type+":"+item.id]||""} onChange={e=>setDeadReasons(v=>({...v,[item.resource_type+":"+item.id]:e.target.value}))} placeholder="Explain why this failed event or job should be replayed or resolved"/></label><div className="mt-3 flex flex-wrap gap-2">{can("workflow.dead_letters.history")&&<button className={btn} onClick={()=>void showDeadLetterHistory(item.resource_type,item.id)}>Execution history</button>}{can("workflow.dead_letters.replay")&&<button className={primary} disabled={(deadReasons[item.resource_type+":"+item.id]||"").trim().length<3||saving} onClick={()=>void runAction(()=>api!.replayDeadLetter(item.resource_type,item.id,{reason:(deadReasons[item.resource_type+":"+item.id]||"").trim(),idempotency_key:key()}).then(()=>setDeadReasons(v=>({...v,[item.resource_type+":"+item.id]:""}))),"Replay request recorded.")}>Replay</button>}{can("workflow.dead_letters.resolve")&&<button className={btn} disabled={(deadReasons[item.resource_type+":"+item.id]||"").trim().length<3||saving} onClick={()=>void runAction(()=>api!.resolveDeadLetter(item.resource_type,item.id,{reason:(deadReasons[item.resource_type+":"+item.id]||"").trim(),idempotency_key:key()}).then(()=>setDeadReasons(v=>({...v,[item.resource_type+":"+item.id]:""}))),"Dead letter resolved and audited.")}>Resolve</button>}</div></article>)}{selectedDeadLetter&&deadLetterHistory&&<div className={panel}><div className="flex justify-between"><h3 className="font-semibold">Dead-letter execution history</h3><button className={btn} onClick={()=>{setSelectedDeadLetter(null);setDeadLetterHistory(null)}}>Close</button></div><pre className="mt-2 overflow-auto rounded bg-[var(--color-surface-subtle)] p-3 text-xs">{JSON.stringify(deadLetterHistory,null,2)}</pre></div>}{!dead.length&&<p className="text-sm text-[var(--color-text-muted)]">Tidak ada dead-letter yang belum diselesaikan.</p>}</section>}
 </main>;
}

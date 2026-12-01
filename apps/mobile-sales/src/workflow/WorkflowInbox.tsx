import React,{useCallback,useEffect,useMemo,useState} from "react";
import {AppState,Pressable,TextInput} from "react-native";
import {createWorkflowApi} from "@salesx-ai/api-client";
import {NativeInline,NativeStack,NativeSurface,NativeText,useNativeTheme} from "@salesx-ai/design-system/native";
import {useMobileSalesAuth} from "../auth/useMobileSalesAuth";
import {useMobileSalesRealtime} from "../realtime/useMobileSalesRealtime";
type AuthState=ReturnType<typeof useMobileSalesAuth>;
type Workflow= {id:string;workflow_key:string;version:number;name:string;description:string|null;trigger_type:string;status:string};
type Run={id:string;workflow_key?:string;name?:string;status:string;current_step_key:string|null;attempt_count:number;created_at:string;last_error_code:string|null};
type Approval={id:string;resource_type:string;resource_id:string;workflow_run_id:string|null;status:string;request_payload:Record<string,unknown>;created_at:string;assigned_to:string|null};
export function WorkflowInbox({auth}:{auth:AuthState}){
 const {colors}=useNativeTheme();
 const api=useMemo(()=>auth.apiClient&&auth.activeOrganizationId?createWorkflowApi(auth.apiClient,auth.activeOrganizationId):null,[auth.apiClient,auth.activeOrganizationId]);
 const [workflows,setWorkflows]=useState<Workflow[]>([]),[runs,setRuns]=useState<Run[]>([]),[approvals,setApprovals]=useState<Approval[]>([]);
 const [detail,setDetail]=useState<Record<string,unknown>|null>(null),[busy,setBusy]=useState(false),[error,setError]=useState<string|null>(null),[notice,setNotice]=useState<string|null>(null),[approvalReason,setApprovalReason]=useState(""),[approvalResubmissions,setApprovalResubmissions]=useState<Record<string,string>>({});
 const can=(id:string)=>auth.canPerformApiAction(id as Parameters<typeof auth.canPerformApiAction>[0]);
 const refresh=useCallback(async()=>{
  if(!api||auth.status!=="authenticated"||!auth.activeOrganizationId)return;
  try{
   const [w,r,a]=await Promise.all([
    can("workflow.definitions.read")?api.workflows():Promise.resolve([]),
    can("workflow.runs.read")?api.workflowRuns():Promise.resolve([]),
    can("workflow.approvals.read")?api.approvals():Promise.resolve([])
   ]);
   setWorkflows(w as Workflow[]);setRuns(r as Run[]);setApprovals(a as Approval[]);setError(null);
  }catch(e){setError(e instanceof Error?e.message:"Workflow data unavailable.");}
 },[api,auth.status,auth.activeOrganizationId,auth.canPerformApiAction]);
 const realtime=useMobileSalesRealtime(auth,()=>{void refresh();});
 useEffect(()=>{if(auth.status!=="authenticated"||!api)return;void refresh();const sub=AppState.addEventListener("change",s=>{if(s==="active")void refresh()});const timer=setInterval(()=>{if(AppState.currentState==="active")void refresh()},30000);return()=>{sub.remove();clearInterval(timer)}},[auth.status,auth.activeOrganizationId,auth.contextEpoch,api,refresh]);
 const run=async(id:string)=>{if(!api)return;setBusy(true);setError(null);try{await api.startWorkflow(id,{idempotency_key:"mobile-"+Date.now()+"-"+Math.random().toString(36).slice(2),input:{}});setNotice("Workflow run queued.");await refresh()}catch(e){setError(e instanceof Error?e.message:"Workflow run failed.")}finally{setBusy(false)}};
 const openRun=async(id:string)=>{if(!api)return;try{const value=await api.workflowRunDetail(id);setDetail(value as unknown as Record<string,unknown>)}catch(e){setError(e instanceof Error?e.message:"Execution detail unavailable.")}};
 const openApproval=async(id:string)=>{if(!api)return;try{const value=await api.approvalDetail(id);setDetail(value as unknown as Record<string,unknown>)}catch(e){setError(e instanceof Error?e.message:"Approval detail unavailable.")}};
 if(!api||(!can("workflow.definitions.read")&&!can("workflow.runs.read")&&!can("workflow.approvals.read")))return null;
 return <NativeSurface elevation="sm" radius="2xl" style={{padding:18}}>
  <NativeStack gap="3">
   <NativeInline style={{justifyContent:"space-between",alignItems:"center"}}>
    <NativeStack gap="0"><NativeText variant="title" weight="bold">Workflow & Approval</NativeText><NativeText variant="caption" color={colors.textSecondary}>{realtime.connected?"Private Realtime connected":"Realtime reconnecting · polling fallback"}</NativeText></NativeStack>
    <Pressable onPress={()=>void refresh()}><NativeText color={colors.primary}>Refresh</NativeText></Pressable>
   </NativeInline>
   {error&&<NativeText color="#B91C1C">{error}</NativeText>}
   {notice&&<NativeText color={colors.primary}>{notice}</NativeText>}
   {can("workflow.definitions.read")&&<NativeStack gap="2"><NativeText weight="semibold">Available workflows</NativeText>
    {workflows.map(w=><NativeSurface key={w.id} elevation="sm" radius="lg" style={{padding:12}}><NativeStack gap="2"><NativeText weight="semibold">{w.name}</NativeText><NativeText variant="caption" color={colors.textSecondary}>{w.workflow_key} · v{w.version} · {w.status}</NativeText>{w.description&&<NativeText color={colors.textSecondary}>{w.description}</NativeText>}{w.status==="active"&&can("workflow.runs.create")&&<Pressable disabled={busy} onPress={()=>void run(w.id)}><NativeText color={colors.primary}>{busy?"Processing…":"Run workflow"}</NativeText></Pressable>}</NativeStack></NativeSurface>)}
    {workflows.length===0&&<NativeText variant="caption" color={colors.textSecondary}>No workflow definitions available.</NativeText>}
   </NativeStack>}
   {can("workflow.runs.read")&&<NativeStack gap="2"><NativeText weight="semibold">Recent executions</NativeText>
    {runs.map(r=><NativeSurface key={r.id} elevation="sm" radius="lg" style={{padding:12}}><NativeStack gap="1"><NativeInline style={{justifyContent:"space-between"}}><NativeText weight="semibold">{r.name||r.workflow_key||"Workflow run"}</NativeText><NativeText variant="caption" color={colors.primary}>{r.status}</NativeText></NativeInline><NativeText variant="caption" color={colors.textSecondary}>{r.current_step_key||"—"} · {new Date(r.created_at).toLocaleString()} · retries {r.attempt_count}</NativeText>{r.last_error_code&&<NativeText variant="caption" color="#B91C1C">{r.last_error_code}</NativeText>}<Pressable onPress={()=>void openRun(r.id)}><NativeText color={colors.primary}>Execution detail</NativeText></Pressable></NativeStack></NativeSurface>)}
    {runs.length===0&&<NativeText variant="caption" color={colors.textSecondary}>No execution history.</NativeText>}
   </NativeStack>}
   {can("workflow.approvals.read")&&<NativeStack gap="2"><NativeText weight="semibold">Approval inbox</NativeText>
    {approvals.map(a=><NativeSurface key={a.id} elevation="sm" radius="lg" style={{padding:12}}><NativeStack gap="1"><NativeInline style={{justifyContent:"space-between"}}><NativeText weight="semibold">{a.resource_type}</NativeText><NativeText variant="caption" color={colors.primary}>{a.status}</NativeText></NativeInline><NativeText variant="caption" color={colors.textSecondary}>{a.id} · {new Date(a.created_at).toLocaleString()}</NativeText><Pressable onPress={()=>void openApproval(a.id)}><NativeText color={colors.primary}>Request & decision history</NativeText></Pressable>{a.status==="revision_requested"&&can("workflow.approvals.resubmit")&&<NativeStack gap="2"><TextInput value={approvalResubmissions[a.id]??JSON.stringify(a.request_payload,null,2)} onChangeText={value=>setApprovalResubmissions(current=>({...current,[a.id]:value}))} multiline style={{minHeight:100,borderWidth:1,borderColor:colors.border,borderRadius:10,padding:10,color:colors.textPrimary}} placeholderTextColor={colors.textSecondary}/><Pressable disabled={busy} onPress={()=>void (async()=>{setBusy(true);setError(null);try{const parsed=JSON.parse(approvalResubmissions[a.id]??JSON.stringify(a.request_payload));if(!parsed||typeof parsed!=="object"||Array.isArray(parsed))throw new Error("Request payload must be a JSON object.");await api!.resubmitApproval(a.id,parsed as Record<string,unknown>);setApprovalResubmissions(current=>({...current,[a.id]:""}));setNotice("Revised request resubmitted.");await refresh()}catch(e){setError(e instanceof Error?e.message:"Revision resubmission failed.")}finally{setBusy(false)}})()}><NativeText color={colors.primary}>Resubmit revised request</NativeText></Pressable></NativeStack>}{a.status==="pending"&&can("workflow.approvals.decide")&&<NativeStack gap="2"><TextInput value={approvalReason} onChangeText={setApprovalReason} placeholder="Reason for decision (required)" multiline style={{minHeight:72,borderWidth:1,borderColor:colors.border,borderRadius:10,padding:10,color:colors.textPrimary}} placeholderTextColor={colors.textSecondary}/><NativeInline style={{gap:16}}><Pressable disabled={busy||approvalReason.trim().length<3} onPress={()=>void (async()=>{setBusy(true);setError(null);try{await api!.decideApproval(a.id,"approved",approvalReason.trim());setApprovalReason("");setNotice("Approval approved.");await refresh()}catch(e){setError(e instanceof Error?e.message:"Approval decision failed.")}finally{setBusy(false)}})()}><NativeText color={colors.primary}>Approve</NativeText></Pressable><Pressable disabled={busy||approvalReason.trim().length<3} onPress={()=>void (async()=>{setBusy(true);setError(null);try{await api!.decideApproval(a.id,"rejected",approvalReason.trim());setApprovalReason("");setNotice("Approval rejected.");await refresh()}catch(e){setError(e instanceof Error?e.message:"Approval decision failed.")}finally{setBusy(false)}})()}><NativeText color={colors.textSecondary}>Reject</NativeText></Pressable><Pressable disabled={busy||approvalReason.trim().length<3} onPress={()=>void (async()=>{setBusy(true);setError(null);try{await api!.requestApprovalRevision(a.id,approvalReason.trim());setApprovalReason("");setNotice("Revision requested.");await refresh()}catch(e){setError(e instanceof Error?e.message:"Revision request failed.")}finally{setBusy(false)}})()}><NativeText color={colors.textSecondary}>Request revision</NativeText></Pressable></NativeInline></NativeStack>}</NativeStack></NativeSurface>)}
    {approvals.length===0&&<NativeText variant="caption" color={colors.textSecondary}>No approval assigned or requested by this account.</NativeText>}
   </NativeStack>}
   {detail&&<NativeSurface elevation="sm" radius="lg" style={{padding:12}}><NativeInline style={{justifyContent:"space-between"}}><NativeText weight="semibold">Detail</NativeText><Pressable onPress={()=>setDetail(null)}><NativeText color={colors.primary}>Close</NativeText></Pressable></NativeInline><NativeText variant="caption" color={colors.textSecondary}>{JSON.stringify(detail,null,2)}</NativeText></NativeSurface>}
  </NativeStack>
 </NativeSurface>;
}

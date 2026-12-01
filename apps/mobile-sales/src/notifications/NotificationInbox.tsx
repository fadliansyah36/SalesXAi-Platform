import React,{useCallback,useEffect,useMemo,useState} from "react";
import {AppState,Pressable} from "react-native";
import {createWorkflowApi} from "@salesx-ai/api-client";
import {useMobileSalesRealtime} from "../realtime/useMobileSalesRealtime";
import {useMobileSalesAuth} from "../auth/useMobileSalesAuth";
import {useMobileSalesAuth} from "../auth/useMobileSalesAuth";
import {useMobileSalesRealtime} from "../realtime/useMobileSalesRealtime";
import {NativeInline,NativeStack,NativeSurface,NativeText,useNativeTheme} from "@salesx-ai/design-system/native";

type AuthProps=ReturnType<typeof useMobileSalesAuth>;
type Item={id:string;category:string;title:string;body:string;read_at:string|null;created_at:string;action_url:string|null;};

export function NotificationInbox({auth}:{auth:AuthProps}){
 const {colors}=useNativeTheme();
 const [items,setItems]=useState<Item[]>([]);
 const [busy,setBusy]=useState(false);
 const [error,setError]=useState<string|null>(null);
 const api=useMemo(()=>auth.apiClient&&auth.activeOrganizationId?createWorkflowApi(auth.apiClient,auth.activeOrganizationId):null,[auth.apiClient,auth.activeOrganizationId]);
 const refresh=useCallback(async()=>{
  if(!api)return;
  setBusy(true);setError(null);
  try{setItems(await api.notifications(false,30) as Item[]);}
  catch(cause){setError(cause instanceof Error?cause.message:"Notifikasi tidak dapat dimuat.");}
  finally{setBusy(false);}
 },[api]);
 useEffect(()=>{
  if(auth.status!=="authenticated"||!auth.canPerformApiAction("notification.inbox.read")){setItems([]);return;}
  void refresh();
  const subscription=AppState.addEventListener("change",state=>{if(state==="active")void refresh();});
  const timer=setInterval(()=>{if(AppState.currentState==="active")void refresh();},30_000);
  return()=>{subscription.remove();clearInterval(timer);};
 },[auth.status,auth.activeOrganizationId,auth.contextEpoch,refresh]);
 const realtime=useMobileSalesRealtime(auth,()=>{void refresh();});
 const realtime=useMobileSalesRealtime(auth,()=>{void refresh();});
 const markRead=async(id:string)=>{
  if(!api)return;
  try{await api.markNotificationRead(id);setItems(current=>current.map(item=>item.id===id?{...item,read_at:new Date().toISOString()}:item));}
  catch(cause){setError(cause instanceof Error?cause.message:"Status notifikasi tidak dapat diperbarui.");}
 };
 if(!api||!auth.canPerformApiAction("notification.inbox.read"))return null;
 return <NativeSurface elevation="sm" radius="2xl" style={{padding:18}}>
  <NativeStack gap="3">
   <NativeInline style={{justifyContent:"space-between",alignItems:"center"}}>
    <NativeStack gap="0"><NativeText variant="title" weight="bold">Notifikasi</NativeText><NativeText variant="caption" color={colors.textSecondary}>Inbox akun · {realtime.connected?"Realtime aktif":"polling fallback"}</NativeText></NativeStack>
    <Pressable onPress={()=>void refresh()} accessibilityRole="button"><NativeText color={colors.primary}>{busy?"Memuat…":"Refresh"}</NativeText></Pressable>
   </NativeInline>
   {error&&<NativeText color="#B91C1C">{error}</NativeText>}
   {items.map(item=><NativeSurface key={item.id} elevation="sm" radius="lg" style={{padding:12}}>
    <NativeStack gap="2">
     <NativeInline style={{justifyContent:"space-between",alignItems:"center"}}>
      <NativeText variant="caption" color={colors.textSecondary}>{item.category}</NativeText>
      {!item.read_at&&<NativeText variant="caption" color={colors.primary}>Baru</NativeText>}
     </NativeInline>
     <NativeText weight="semibold">{item.title}</NativeText>
     {item.body&&<NativeText color={colors.textSecondary}>{item.body}</NativeText>}
     <NativeInline style={{justifyContent:"space-between",alignItems:"center"}}>
      <NativeText variant="caption" color={colors.textSecondary}>{new Date(item.created_at).toLocaleString()}</NativeText>
      {!item.read_at&&<Pressable onPress={()=>void markRead(item.id)} accessibilityRole="button"><NativeText color={colors.primary}>Tandai dibaca</NativeText></Pressable>}
     </NativeInline>
    </NativeStack>
   </NativeSurface>)}
   {items.length===0&&!busy&&<NativeText color={colors.textSecondary}>Belum ada notifikasi.</NativeText>}
  </NativeStack>
 </NativeSurface>;
}

'use client';

import { useCallback, useEffect, useMemo, useState } from 'react';
import { createWorkflowApi } from '@salesx-ai/api-client';
import { useSalesXAuth } from '@/components/providers/AppProviders';
import { useSalesXRealtime } from '@/components/realtime/useSalesXRealtime';
import type { NotificationItem } from '@/lib/salesx-data';

function timeAgo(value:string):string {
  const minutes=Math.max(0,Math.floor((Date.now()-new Date(value).getTime())/60000));
  if(minutes<1)return 'Baru saja';
  if(minutes<60)return `${minutes} menit lalu`;
  if(minutes<1440)return `${Math.floor(minutes/60)} jam lalu`;
  return `${Math.floor(minutes/1440)} hari lalu`;
}

export function useTenantNotifications(){
  const auth=useSalesXAuth();
  const api=useMemo(
    ()=>auth.apiClient&&auth.activeOrganizationId?createWorkflowApi(auth.apiClient,auth.activeOrganizationId):null,
    [auth.apiClient,auth.activeOrganizationId],
  );
  const [notifications,setNotifications]=useState<NotificationItem[]>([]);
  const [loading,setLoading]=useState(false);
  const [error,setError]=useState<string|null>(null);

  const refresh=useCallback(async()=>{
    if(auth.status!=='authenticated'||!api||!auth.canPerformApiAction('notification.inbox.read')){
      setNotifications([]);
      return;
    }
    setLoading(true);
    try{
      const records=await api.notifications(false,100);
      setNotifications(records.map(record=>({
        id:record.id,
        title:record.title,
        detail:record.body,
        timeAgo:timeAgo(record.created_at),
        category:['system','security'].includes(record.category)?'Sistem' as const:'Aktivitas' as const,
        read:Boolean(record.read_at),
      })));
      setError(null);
    }catch(cause){
      setError(cause instanceof Error?cause.message:'Notifikasi gagal dimuat dari server.');
    }finally{setLoading(false);}
  },[auth.status,auth.canPerformApiAction,api]);

  useSalesXRealtime(()=>{void refresh();});

  const realtime=useSalesXRealtime(()=>{void refresh();});

  useEffect(()=>{
    void refresh();
    if(auth.status!=='authenticated'||!api)return;
    const timer=window.setInterval(()=>void refresh(),30000);
    return()=>window.clearInterval(timer);
  },[auth.status,api,refresh]);

  const markAllRead=useCallback(async()=>{
    if(!api)return;
    await api.markAllNotificationsRead();
    setNotifications(current=>current.map(item=>({...item,read:true})));
    setError(null);
  },[api]);

  const markRead=useCallback(async(id:string)=>{
    if(!api)return;
    await api.markNotificationRead(id);
    setNotifications(current=>current.map(item=>item.id===id?{...item,read:true}:item));
  },[api]);

  return {notifications,unreadCount:notifications.filter(item=>!item.read).length,loading,error,refresh,markAllRead,markRead,realtimeConnected:realtime.connected,realtimeError:realtime.error};
}

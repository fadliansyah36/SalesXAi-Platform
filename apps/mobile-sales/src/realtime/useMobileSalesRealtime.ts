import {useEffect,useMemo,useRef,useState} from "react";
import {createWorkflowApi} from "@salesx-ai/api-client";
import {useMobileSalesAuth} from "../auth/useMobileSalesAuth";
type RealtimeAuth=Pick<ReturnType<typeof useMobileSalesAuth>,"status"|"apiClient"|"activeOrganizationId"|"contextEpoch">;
type Message={event?:string;payload?:Record<string,unknown>;topic?:string};
export function useMobileSalesRealtime(auth:RealtimeAuth,onEvent:(message:Message)=>void){
 const api=useMemo(()=>auth.apiClient&&auth.activeOrganizationId?createWorkflowApi(auth.apiClient,auth.activeOrganizationId):null,[auth.apiClient,auth.activeOrganizationId]);
 const callback=useRef(onEvent);callback.current=onEvent;
 const [connected,setConnected]=useState(false),[error,setError]=useState<string|null>(null);
 useEffect(()=>{
  if(auth.status!=="authenticated"||!api||!auth.activeOrganizationId){setConnected(false);return;}
  let active=true,attempt=0,ref=0;
  let socket:WebSocket|null=null,reconnectTimer:ReturnType<typeof setTimeout>|null=null,heartbeat:ReturnType<typeof setInterval>|null=null,renew:ReturnType<typeof setTimeout>|null=null;
  const clear=()=>{if(reconnectTimer)clearTimeout(reconnectTimer);if(heartbeat)clearInterval(heartbeat);if(renew)clearTimeout(renew);reconnectTimer=null;heartbeat=null;renew=null;};
  const connect=async()=>{
   try{
    const session=await api.realtimeToken();if(!active)return;
    socket=new WebSocket(session.realtime_url+"?apikey="+encodeURIComponent(session.publishable_key)+"&vsn=1.0.0");
    socket.onopen=()=>{
     if(!active||!socket)return;attempt=0;setConnected(true);setError(null);
     for(const topic of session.topics){const joinRef=String(++ref);socket.send(JSON.stringify({topic:"realtime:"+topic,event:"phx_join",payload:{config:{broadcast:{ack:false,self:false},presence:{key:""},private:true},access_token:session.access_token},ref:joinRef,join_ref:joinRef}));}
     heartbeat=setInterval(()=>{if(socket?.readyState===WebSocket.OPEN)socket.send(JSON.stringify({topic:"phoenix",event:"heartbeat",payload:{},ref:String(++ref)}));},25000);
     renew=setTimeout(()=>socket?.close(4001,"Realtime token renewal"),Math.max(30000,(session.expires_in-30)*1000));
    };
    socket.onmessage=(event)=>{
     try{const message=JSON.parse(String(event.data)) as Message;const payload=message.payload||{};
      if(message.event==="phx_error"||message.event==="phx_close"){setConnected(false);setError("Realtime channel closed; reconnecting.");return;}
      if(message.event==="broadcast"||typeof payload.event==="string")callback.current({event:String(payload.event||message.event||""),payload:(payload.payload as Record<string,unknown>)||payload,topic:message.topic});
     }catch{setError("Realtime message parse failed.");}
    };
    socket.onerror=()=>{setConnected(false);setError("Realtime connection error; polling remains active.");};
    socket.onclose=()=>{setConnected(false);clear();if(!active)return;const wait=Math.min(30000,1000*Math.pow(2,Math.min(attempt++,5)));reconnectTimer=setTimeout(()=>void connect(),wait);};
   }catch(cause){setConnected(false);setError(cause instanceof Error?cause.message:"Realtime unavailable.");if(active){const wait=Math.min(30000,1000*Math.pow(2,Math.min(attempt++,5)));reconnectTimer=setTimeout(()=>void connect(),wait);}}
  };
  void connect();
  return()=>{active=false;clear();socket?.close(1000,"Unmounted");};
 },[auth.status,auth.activeOrganizationId,auth.contextEpoch,api]);
 return {connected,error};
}

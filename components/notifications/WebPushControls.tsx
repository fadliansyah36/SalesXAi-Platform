'use client';
import {useMemo,useState} from "react";
import {createWorkflowApi} from "@salesx-ai/api-client";
import {useSalesXAuth} from "@/components/providers/AppProviders";

function decodeBase64Url(value:string):Uint8Array{
 const normalized=value.replace(/-/g,"+").replace(/_/g,"/");
 const padded=normalized+"=".repeat((4-normalized.length%4)%4);
 const binary=atob(padded);const bytes=new Uint8Array(binary.length);
 for(let i=0;i<binary.length;i++)bytes[i]=binary.charCodeAt(i);
 return bytes;
}
async function endpointHash(endpoint:string):Promise<string>{
 const digest=await crypto.subtle.digest("SHA-256",new TextEncoder().encode(endpoint));
 return Array.from(new Uint8Array(digest)).map(x=>x.toString(16).padStart(2,"0")).join("");
}
export function WebPushControls(){
 const auth=useSalesXAuth();
 const api=useMemo(()=>auth.apiClient&&auth.activeOrganizationId?createWorkflowApi(auth.apiClient,auth.activeOrganizationId):null,[auth.apiClient,auth.activeOrganizationId]);
 const [busy,setBusy]=useState(false),[message,setMessage]=useState<string|null>(null),[error,setError]=useState<string|null>(null);
 const supported=typeof window!=="undefined"&&"serviceWorker" in navigator&&"PushManager" in window&&"Notification" in window;
 const subscribe=async()=>{
  if(!api||!supported)return;setBusy(true);setError(null);setMessage(null);
  try{
   const config=await api.pushConfig();if(!config.enabled||!config.public_key)throw new Error("VAPID public key belum dikonfigurasi di environment backend.");
   const permission=await Notification.requestPermission();if(permission!=="granted")throw new Error("Izin notifikasi browser tidak diberikan.");
   const registration=await navigator.serviceWorker.register("/sw.js",{scope:"/"});
   const subscription=await registration.pushManager.subscribe({userVisibleOnly:true,applicationServerKey:decodeBase64Url(config.public_key) as BufferSource});
   const value=subscription.toJSON();
   if(!value.endpoint||!value.keys?.p256dh||!value.keys?.auth)throw new Error("Browser tidak mengembalikan subscription keys yang valid.");
   await api.subscribeWebPush({endpoint:value.endpoint,keys:{p256dh:value.keys.p256dh,auth:value.keys.auth},expiration_time:value.expirationTime?new Date(value.expirationTime).toISOString():null});
   setMessage("Perangkat ini berhasil berlangganan Web Push.");
  }catch(cause){setError(cause instanceof Error?cause.message:"Web Push subscription gagal.");}
  finally{setBusy(false);}
 };
 const unsubscribe=async()=>{
  if(!api||!supported)return;setBusy(true);setError(null);setMessage(null);
  try{
   const registration=await navigator.serviceWorker.ready;const subscription=await registration.pushManager.getSubscription();
   if(!subscription){setMessage("Tidak ada subscription aktif pada browser ini.");return;}
   await api.unsubscribeWebPush({endpoint_hash:await endpointHash(subscription.endpoint)});
   await subscription.unsubscribe();setMessage("Web Push dinonaktifkan untuk perangkat ini.");
  }catch(cause){setError(cause instanceof Error?cause.message:"Web Push unsubscribe gagal.");}
  finally{setBusy(false);}
 };
 if(!auth.canPerformApiAction("notification.push.config"))return null;
 return <section className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-4">
  <div className="flex flex-wrap items-center justify-between gap-3"><div><h3 className="font-semibold">Web Push</h3><p className="mt-1 text-xs text-[var(--color-text-muted)]">Kelola subscription browser untuk notifikasi di luar aplikasi.</p></div><div className="flex gap-2"><button type="button" disabled={busy||!supported} onClick={()=>void subscribe()} className="rounded-lg bg-[var(--color-brand-600)] px-3 py-2 text-xs font-semibold text-white disabled:opacity-50">{busy?"Processing…":"Enable"}</button><button type="button" disabled={busy||!supported} onClick={()=>void unsubscribe()} className="rounded-lg border border-[var(--color-border)] px-3 py-2 text-xs font-semibold disabled:opacity-50">Disable</button></div></div>
  {!supported&&<p className="mt-2 text-xs text-amber-700">Browser ini tidak mendukung Web Push.</p>}
  {message&&<p role="status" className="mt-2 text-xs text-emerald-700">{message}</p>}
  {error&&<p role="alert" className="mt-2 text-xs text-red-600">{error}</p>}
 </section>;
}

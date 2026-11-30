'use client';

import {useEffect,useRef} from "react";
import {getSalesXPortalUrlForPath,getSalesXPortalKeyForPath} from "@/components/auth/portalUrls";
import {getPreferredPortalPath} from "@salesx-ai/permissions";
import type {PortalKey} from "@salesx-ai/shared-types";
import {useSalesXAuth} from "@/components/providers/AppProviders";

/** UX routing guard only. FastAPI remains the authorization authority for every API action. */
export function usePortalRouteGuard(portal:PortalKey){
 const auth=useSalesXAuth();
 const redirecting=useRef(false);
 useEffect(()=>{
  if(auth.status!=="authenticated"){redirecting.current=false;return;}
  if(auth.canAccessPortal(portal)){redirecting.current=false;return;}
  if(redirecting.current)return;
  redirecting.current=true;
  const memberships=(auth.context?.memberships??[]).filter(membership=>membership.status==="active");
  const priority:Record<string,number>={"/company":0,"/supervisor":1,"/distributor":2,"/principal":3,"/portal":4,"/customer":5};
  const targetMembership=memberships.map(membership=>({
    membership,
    destination:getPreferredPortalPath([...(auth.context?.platform_permissions??[]),...membership.permissions]),
  })).filter((candidate):candidate is {membership:typeof memberships[number];destination:string}=>typeof candidate.destination==="string"&&candidate.destination!=="/super-admin"&&!candidate.destination.startsWith("/admin"))
    .sort((a,b)=>(priority[a.destination]??99)-(priority[b.destination]??99))[0]??null;
  const destination=targetMembership?.destination??null;
  const target=destination?getSalesXPortalKeyForPath(destination):null;
  if(target&&targetMembership&&target!==portal){
   auth.setActiveOrganization(targetMembership.membership.organization_id);
   void auth.createPortalHandoff(target,targetMembership.membership.organization_id)
    .then(url=>window.location.replace(url))
    .catch(()=>{
     // Never fall back to a cross-origin portal URL without a one-time session ticket.
     // Reset the guard so an explicit auth/session refresh can retry without a redirect loop.
     redirecting.current=false;
     window.dispatchEvent(new CustomEvent("salesx:portal-handoff-failed",{detail:{target,organizationId:targetMembership.membership.organization_id}}));
    });
  }else{
   // No authorized destination (or a same-portal fallback): remain on this origin.
   redirecting.current=false;
   window.dispatchEvent(new CustomEvent("salesx:portal-access-denied",{detail:{portal}}));
  }
 },[auth.status,auth.activeMembership,auth.context,auth.canAccessPortal,auth.createPortalHandoff,auth.setActiveOrganization,portal]);
}

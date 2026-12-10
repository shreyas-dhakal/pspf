"use client";

import * as React from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, ApiError, credentials, setUnauthorisedHandler, type Me, type Organisation, type Scope } from "@/lib/api";

interface AuthState {
  ready: boolean;
  token: string | null;
  me: Me | undefined;
  orgs: Organisation[];
  orgsLoading: boolean;
  org: Organisation | undefined;
  scopes: Scope[];
  scopesLoading: boolean;
  scope: Scope | undefined;
  login: (email: string, password: string) => Promise<void>;
  register: (email: string, password: string, displayName: string) => Promise<void>;
  logout: () => void;
  switchOrg: (id: string) => void;
  switchScope: (id: string | null) => void;
  refreshOrgs: () => Promise<void>;
  refreshScopes: () => Promise<void>;
}

const Ctx = React.createContext<AuthState | null>(null);
const SCOPE_KEY = "lt.scope";

function readScope(): string | null {
  try {
    return window.localStorage.getItem(SCOPE_KEY);
  } catch {
    return null;
  }
}

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const qc = useQueryClient();
  const [ready, setReady] = React.useState(false);
  const [token, setToken] = React.useState<string | null>(null);
  const [orgId, setOrgId] = React.useState<string | null>(null);
  const [scopeId, setScopeId] = React.useState<string | null>(null);

  React.useEffect(() => {
    // Hydrate the persisted session once on the client.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setToken(credentials.token);
    setOrgId(credentials.orgId);
    setScopeId(readScope());
    setReady(true);
  }, []);

  const logout = React.useCallback(() => {
    credentials.token = null;
    credentials.orgId = null;
    setToken(null);
    setOrgId(null);
    qc.clear();
  }, [qc]);

  React.useEffect(() => {
    setUnauthorisedHandler(() => {
      if (credentials.token) logout();
    });
    return () => setUnauthorisedHandler(null);
  }, [logout]);

  const meQ = useQuery({
    queryKey: ["auth", "me", token],
    queryFn: () => api<Me>("/auth/me", { noOrg: true }),
    enabled: ready && !!token,
    retry: false,
  });
  const orgsQ = useQuery({
    queryKey: ["organisations", token],
    queryFn: () => api<Organisation[]>("/organisations", { noOrg: true }),
    enabled: ready && !!token,
    retry: false,
  });

  const orgs = React.useMemo(() => orgsQ.data ?? [], [orgsQ.data]);
  const org = React.useMemo(() => orgs.find((o) => o.id === orgId) ?? orgs[0], [orgs, orgId]);

  // Keep the stored org id valid: fall back to the first membership.
  React.useEffect(() => {
    if (org && credentials.orgId !== org.id) {
      credentials.orgId = org.id;
      // eslint-disable-next-line react-hooks/set-state-in-effect
      setOrgId(org.id);
    }
  }, [org]);

  const scopesQ = useQuery({
    queryKey: ["scopes", org?.id],
    queryFn: () => api<Scope[]>("/organisations/scopes"),
    enabled: !!token && !!org,
    retry: false,
  });
  const scopes = React.useMemo(() => scopesQ.data ?? [], [scopesQ.data]);
  const scope = React.useMemo(() => scopes.find((s) => s.id === scopeId) ?? scopes[0], [scopes, scopeId]);

  const login = React.useCallback(
    async (email: string, password: string) => {
      const res = await api<{ access_token: string }>("/auth/login", { body: { email, password }, noOrg: true });
      credentials.token = res.access_token;
      qc.clear();
      setToken(res.access_token);
    },
    [qc],
  );

  const register = React.useCallback(
    async (email: string, password: string, displayName: string) => {
      await api("/auth/register", { body: { email, password, display_name: displayName }, noOrg: true });
      await login(email, password);
    },
    [login],
  );

  const switchOrg = React.useCallback(
    (id: string) => {
      credentials.orgId = id;
      setOrgId(id);
      setScopeId(null);
      try {
        window.localStorage.removeItem(SCOPE_KEY);
      } catch {
        /* ignore */
      }
      // Org-scoped caches must never leak across tenants.
      qc.removeQueries({ predicate: (q) => q.queryKey[0] === "org" });
    },
    [qc],
  );

  const switchScope = React.useCallback((id: string | null) => {
    setScopeId(id);
    try {
      if (id) window.localStorage.setItem(SCOPE_KEY, id);
      else window.localStorage.removeItem(SCOPE_KEY);
    } catch {
      /* ignore */
    }
  }, []);

  const value: AuthState = {
    ready,
    token,
    me: meQ.data,
    orgs,
    orgsLoading: orgsQ.isLoading,
    org,
    scopes,
    scopesLoading: scopesQ.isLoading,
    scope,
    login,
    register,
    logout,
    switchOrg,
    switchScope,
    refreshOrgs: async () => {
      await qc.invalidateQueries({ queryKey: ["organisations"] });
    },
    refreshScopes: async () => {
      await qc.invalidateQueries({ queryKey: ["scopes"] });
    },
  };

  // An expired/invalid token surfaces as 401 on /auth/me.
  React.useEffect(() => {
    if (meQ.error instanceof ApiError && meQ.error.status === 401) logout();
  }, [meQ.error, logout]);

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useAuth(): AuthState {
  const v = React.useContext(Ctx);
  if (!v) throw new Error("useAuth must be used inside AuthProvider");
  return v;
}

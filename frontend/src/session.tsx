import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { get, post, stored, whenSignedOut } from "./api";

export interface Me {
  user: { id: string; email: string; name: string };
  workspaces: { id: string; name: string; role: "owner" | "member" | "viewer" }[];
  /** Null when the person belongs to no workspace (for instance after being removed from their only one). */
  workspace_id: string | null;
  role: "owner" | "member" | "viewer" | null;
}

interface Session {
  me: Me | null;
  checking: boolean;
  /** True when the server ended the session (expired or revoked), so the sign-in screen can say why. */
  ended: boolean;
  canWrite: boolean;
  isOwner: boolean;
  signIn: (token: string) => Promise<void>;
  signOut: () => Promise<void>;
  switchTo: (workspace: string) => void;
  refresh: () => Promise<void>;
}

const Ctx = createContext<Session | null>(null);

export function SessionProvider({ children }: { children: ReactNode }) {
  const [me, setMe] = useState<Me | null>(null);
  const [checking, setChecking] = useState(true);
  const [ended, setEnded] = useState(false);

  const refresh = useCallback(async () => {
    if (!stored.get("session")) {
      setMe(null);
      setChecking(false);
      return;
    }
    try {
      const found = await get<Me>("/api/auth/me");
      if (stored.get("workspace") && stored.get("workspace") !== found.workspace_id) stored.set("workspace", "");
      setMe(found);
    } catch {
      setMe(null);
    } finally {
      setChecking(false);
    }
  }, []);

  useEffect(() => {
    whenSignedOut(() => {
      setMe(null);
      setEnded(true);
    });
    refresh();
  }, [refresh]);

  const value: Session = {
    me,
    checking,
    ended,
    canWrite: !!me?.role && me.role !== "viewer",
    isOwner: me?.role === "owner",
    signIn: async (token) => {
      stored.set("session", token);
      stored.set("workspace", "");
      setEnded(false);
      await refresh();
    },
    signOut: async () => {
      await post("/api/auth/logout").catch(() => undefined);
      stored.set("session", "");
      stored.set("workspace", "");
      setEnded(false);
      setMe(null);
    },
    switchTo: (workspace) => {
      stored.set("workspace", workspace);
      window.location.assign("/");
    },
    refresh,
  };
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useSession(): Session {
  const session = useContext(Ctx);
  if (!session) throw new Error("useSession outside SessionProvider");
  return session;
}

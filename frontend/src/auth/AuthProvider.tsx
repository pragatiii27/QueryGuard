import { useQueryClient } from "@tanstack/react-query";
import { createContext, type ReactNode, useContext, useEffect, useMemo, useState } from "react";
import { refreshSession, setSignedOutHandler, type User } from "../api/client";

type Auth = {
  /** undefined = still checking, null = signed out */
  user: User | null | undefined;
  setUser: (user: User | null) => void;
};

const AuthContext = createContext<Auth | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>();
  const queryClient = useQueryClient();

  useEffect(() => {
    setSignedOutHandler(() => setUser(null));
    refreshSession().then(setUser, () => setUser(null));
  }, []);

  useEffect(() => {
    // The next person on this computer must not see cached data.
    if (user === null) queryClient.clear();
  }, [user, queryClient]);

  const value = useMemo(() => ({ user, setUser }), [user]);
  return <AuthContext value={value}>{children}</AuthContext>;
}

export function useAuth(): Auth {
  const auth = useContext(AuthContext);
  if (!auth) throw new Error("useAuth needs an AuthProvider");
  return auth;
}

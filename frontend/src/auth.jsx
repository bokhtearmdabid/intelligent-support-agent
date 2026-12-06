import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { api } from "./api.js";

const AuthContext = createContext(null);
const ANONYMOUS = { status: "anonymous", user: null };

export function AuthProvider({ children }) {
  const [state, setState] = useState({ status: "loading", user: null });

  useEffect(() => {
    let cancelled = false;
    api
      .me()
      .then((user) => !cancelled && setState({ status: "authenticated", user }))
      .catch(() => !cancelled && setState(ANONYMOUS)); // লগইন নেই, বা সার্ভার বন্ধ: দুই ক্ষেত্রেই login পাতা
    return () => {
      cancelled = true;
    };
  }, []);

  const login = useCallback(async (email, password) => {
    const user = await api.login(email, password);
    setState({ status: "authenticated", user });
    return user;
  }, []);

  const register = useCallback(
    async (fields) => {
      await api.register(fields);
      return login(fields.email, fields.password);
    },
    [login],
  );

  const logout = useCallback(async () => {
    try {
      await api.logout();
    } finally {
      setState(ANONYMOUS);
    }
  }, []);

  const expire = useCallback(() => setState(ANONYMOUS), []);

  const value = useMemo(
    () => ({ ...state, login, register, logout, expire }),
    [state, login, register, logout, expire],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const value = useContext(AuthContext);
  if (!value) throw new Error("useAuth must be used inside <AuthProvider>");
  return value;
}